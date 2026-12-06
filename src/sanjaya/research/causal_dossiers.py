"""Causal assumption dossiers, backdoor identification, and negative controls (Chapter 31.3 / F62).

Implements capability 62 (ADR-070):
- Stores a pre-registered versioned causal graph, estimand, identification argument,
  confounder assumptions, treatment timing rule, negative controls, and sensitivity bounds.
- Evaluates exact Pearl backdoor d-separation across the primary graph and alternative
  plausible graphs; marks any causal narrative ``unidentified`` whenever an unblocked
  backdoor path cannot be closed with observed non-descendants of treatment.
- Tests synthetic common-cause data (where naive correlation implies a false effect while
  backdoor adjustment recovers ~0), placebo treatments, and pre-treatment outcomes using
  mean-centered, L2-scaled high-precision Decimal OLS.
- Shows explicitly whether sign or magnitude changes across alternative plausible graphs
  and leaves residual identification uncertainty explicit even when refutations pass.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]
IdentificationStatus = Literal["identified", "unidentified"]

ZERO = Decimal("0")
ONE = Decimal("1")
_EPS = Decimal("1e-12")
_NEG_EPS = Decimal("-1e-12")
_REL_PIVOT_TOL = Decimal("1e-18")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_HEX_CHARS = frozenset("0123456789abcdef")


class CausalDossierError(ValueError):
    """Invalid causal DAG, post-hoc evaluation attempt, or degenerate regression matrix."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise CausalDossierError(f"{name} must be a finite Decimal")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise CausalDossierError(f"{name} must be an integer >= {minimum}")


def _sign_of(val: Decimal) -> int:
    with localcontext(_CTX):
        if val > _EPS:
            return 1
        if val < _NEG_EPS:
            return -1
        return 0


class CausalGraph(_Record):
    """Directed acyclic graph encoding causal assumptions and unobserved confounders."""

    graph_id: Ref
    version: Annotated[StrictInt, Field(ge=1)]
    description: Ref
    nodes: tuple[Ref, ...] = Field(min_length=2)
    edges: tuple[tuple[Ref, Ref], ...] = ()
    unobserved_nodes: tuple[Ref, ...] = ()

    @model_validator(mode="after")
    def _validate_dag(self) -> Self:
        node_set = set(self.nodes)
        if len(node_set) != len(self.nodes):
            raise ValueError("graph nodes must be unique")
        if len(set(self.edges)) != len(self.edges):
            raise ValueError("graph edges must be unique")
        if len(set(self.unobserved_nodes)) != len(self.unobserved_nodes):
            raise ValueError("unobserved_nodes must be unique")
        for u in self.unobserved_nodes:
            if u not in node_set:
                raise ValueError(f"unobserved node {u!r} not in nodes")

        adj: dict[str, list[str]] = {n: [] for n in self.nodes}
        indeg: dict[str, int] = dict.fromkeys(self.nodes, 0)
        for src, dst in self.edges:
            if src not in node_set or dst not in node_set:
                raise ValueError(f"edge ({src!r}, {dst!r}) references unknown node")
            if src == dst:
                raise ValueError(f"self-loop not allowed on node {src!r}")
            adj[src].append(dst)
            indeg[dst] += 1

        queue = deque(n for n, d in indeg.items() if d == 0)
        visited = 0
        while queue:
            cur = queue.popleft()
            visited += 1
            for nxt in adj[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    queue.append(nxt)
        if visited != len(self.nodes):
            raise ValueError("causal graph contains a directed cycle")
        return self

    def descendants(self, start: str) -> set[str]:
        if start not in self.nodes:
            raise CausalDossierError(f"node {start!r} not in causal graph {self.graph_id!r}")
        children: dict[str, list[str]] = {n: [] for n in self.nodes}
        for src, dst in self.edges:
            children[src].append(dst)
        seen: set[str] = set()
        stack = list(children[start])
        while stack:
            cur = stack.pop()
            if cur not in seen:
                seen.add(cur)
                stack.extend(children[cur])
        return seen


class CausalAnalysisRegistration(_Record):
    """Pre-registered causal analysis contract frozen BEFORE inspecting evaluation data."""

    dossier_id: Ref
    version: Annotated[StrictInt, Field(ge=1)]
    registered_at: Clock
    treatment: Ref
    outcome: Ref
    estimand_description: Ref
    primary_graph: CausalGraph
    alternative_graphs: tuple[CausalGraph, ...] = ()
    proposed_adjustment_set: tuple[Ref, ...] = ()
    confounder_assumptions: tuple[Ref, ...] = Field(min_length=1)
    treatment_timing_rule: Ref
    placebo_tolerance: PositiveDecimal = Decimal("0.10")
    pre_treatment_tolerance: PositiveDecimal = Decimal("0.10")
    sensitivity_bias_bound: NonNegativeDecimal = Decimal("0.15")

    @model_validator(mode="after")
    def _validate_registration(self) -> Self:
        if self.treatment == self.outcome:
            raise ValueError("treatment and outcome must be distinct nodes")
        if len(set(self.proposed_adjustment_set)) != len(self.proposed_adjustment_set):
            raise ValueError("proposed_adjustment_set must be unique")
        if self.treatment in self.proposed_adjustment_set or self.outcome in (
            self.proposed_adjustment_set
        ):
            raise ValueError("proposed_adjustment_set cannot include treatment or outcome")

        all_graphs = (self.primary_graph, *self.alternative_graphs)
        graph_ids = [g.graph_id for g in all_graphs]
        if len(set(graph_ids)) != len(graph_ids):
            raise ValueError("graph_id values across primary and alternative graphs must be unique")

        for g in all_graphs:
            nodes = set(g.nodes)
            if self.treatment not in nodes or self.outcome not in nodes:
                raise ValueError(
                    f"graph {g.graph_id!r} must contain both treatment and outcome nodes"
                )
            if self.treatment in g.unobserved_nodes or self.outcome in g.unobserved_nodes:
                raise ValueError(
                    f"treatment and outcome cannot be unobserved in graph {g.graph_id!r}"
                )
        return self

    @property
    def registration_sha256(self) -> str:
        payload = self.model_dump(mode="json")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(encoded).hexdigest()


class CausalObservation(_Record):
    """Single unit observation for causal estimation and negative-control refutation."""

    obs_id: Ref
    values: FrozenDecimalMap = Field(min_length=1)
    placebo_treatment: FiniteDecimal | None = None
    pre_treatment_outcome: FiniteDecimal | None = None


@dataclass(frozen=True)
class NegativeControlCheck:
    """Outcome of a placebo-treatment or pre-treatment-outcome negative control."""

    control_name: Literal["placebo_treatment", "pre_treatment_outcome"]
    tested: bool
    passed: bool | None
    estimated_effect: Decimal | None
    tolerance: Decimal
    detail: str

    def __post_init__(self) -> None:
        if self.control_name not in {"placebo_treatment", "pre_treatment_outcome"}:
            raise CausalDossierError(f"invalid control_name: {self.control_name!r}")
        if not isinstance(self.tested, bool):
            raise CausalDossierError("tested must be bool")
        if not self.detail.strip():
            raise CausalDossierError("detail cannot be empty")
        _check_finite(self.tolerance, "tolerance")
        if self.tolerance <= ZERO:
            raise CausalDossierError("tolerance must be positive")
        if self.tested:
            if not isinstance(self.passed, bool) or self.estimated_effect is None:
                raise CausalDossierError(
                    "tested negative control requires bool passed and estimate"
                )
            _check_finite(self.estimated_effect, "estimated_effect")
            with localcontext(_CTX):
                expected_pass = abs(self.estimated_effect) <= self.tolerance
            if self.passed is not expected_pass:
                raise CausalDossierError(
                    "passed flag contradicts abs(estimated_effect) <= tolerance"
                )
        elif self.passed is not None or self.estimated_effect is not None:
            raise CausalDossierError("untested negative control cannot carry passed or estimate")


@dataclass(frozen=True)
class GraphCausalEstimate:
    """Identification verdict, adjusted estimate, and sensitivity bounds for one DAG."""

    graph_id: str
    graph_version: int
    identification_status: IdentificationStatus
    adjustment_set_used: tuple[str, ...] | None
    unblocked_backdoor_paths: tuple[tuple[str, ...], ...]
    naive_estimate: Decimal
    adjusted_estimate: Decimal | None
    sensitivity_low: Decimal | None
    sensitivity_high: Decimal | None
    sign_flips_under_sensitivity: bool | None
    rationale: str

    def __post_init__(self) -> None:
        if not self.graph_id.strip() or not self.rationale.strip():
            raise CausalDossierError("graph_id and rationale cannot be empty")
        _check_int(self.graph_version, "graph_version", minimum=1)
        _check_finite(self.naive_estimate, "naive_estimate")
        if self.adjustment_set_used is not None:
            object.__setattr__(self, "adjustment_set_used", tuple(self.adjustment_set_used))
        object.__setattr__(
            self,
            "unblocked_backdoor_paths",
            tuple(tuple(p) for p in self.unblocked_backdoor_paths),
        )
        if self.identification_status == "identified":
            if (
                self.adjustment_set_used is None
                or self.adjusted_estimate is None
                or self.sensitivity_low is None
                or self.sensitivity_high is None
                or not isinstance(self.sign_flips_under_sensitivity, bool)
            ):
                raise CausalDossierError("identified graph requires adjustment set and estimates")
            if self.unblocked_backdoor_paths:
                raise CausalDossierError("identified graph cannot have unblocked backdoor paths")
            _check_finite(self.adjusted_estimate, "adjusted_estimate")
            _check_finite(self.sensitivity_low, "sensitivity_low")
            _check_finite(self.sensitivity_high, "sensitivity_high")
            if not (self.sensitivity_low <= self.adjusted_estimate <= self.sensitivity_high):
                raise CausalDossierError(
                    "must satisfy sensitivity_low <= adjusted_estimate <= sensitivity_high"
                )
            expected_flip = _sign_of(self.sensitivity_low) != _sign_of(self.sensitivity_high)
            if self.sign_flips_under_sensitivity is not expected_flip:
                raise CausalDossierError(
                    "sign_flips_under_sensitivity contradicts sensitivity bounds"
                )
        elif self.identification_status == "unidentified":
            if (
                self.adjustment_set_used is not None
                or self.adjusted_estimate is not None
                or self.sensitivity_low is not None
                or self.sensitivity_high is not None
                or self.sign_flips_under_sensitivity is not None
            ):
                raise CausalDossierError(
                    "unidentified graph cannot carry adjustment_set_used or causal estimates"
                )
        else:
            raise CausalDossierError(
                f"invalid identification_status: {self.identification_status!r}"
            )


@dataclass(frozen=True)
class CausalDossierReport:
    """Complete pre-registered causal dossier evaluation across alternative graphs and controls."""

    dossier_id: str
    registration_sha256: str
    registered_at: datetime
    evaluated_at: datetime
    sample_size: int
    primary_estimate: GraphCausalEstimate
    alternative_estimates: Mapping[str, GraphCausalEstimate]
    placebo_control: NegativeControlCheck
    pre_treatment_control: NegativeControlCheck
    sign_changes_across_graphs: bool
    magnitude_spread_across_graphs: Decimal | None
    residual_identification_uncertainty: str

    def __post_init__(self) -> None:
        if not self.dossier_id.strip() or not self.residual_identification_uncertainty.strip():
            raise CausalDossierError(
                "dossier_id and residual_identification_uncertainty cannot be empty"
            )
        if len(self.registration_sha256) != 64 or any(
            c not in _HEX_CHARS for c in self.registration_sha256
        ):
            raise CausalDossierError("registration_sha256 must be a 64-character lowercase hex")
        if (
            self.registered_at.tzinfo is None
            or self.registered_at.utcoffset() is None
            or self.evaluated_at.tzinfo is None
            or self.evaluated_at.utcoffset() is None
        ):
            raise CausalDossierError("registered_at and evaluated_at must be timezone-aware")
        if self.evaluated_at.astimezone(UTC) < self.registered_at.astimezone(UTC):
            raise CausalDossierError("evaluated_at cannot precede registered_at")
        _check_int(self.sample_size, "sample_size", minimum=3)
        if not isinstance(self.sign_changes_across_graphs, bool):
            raise CausalDossierError("sign_changes_across_graphs must be bool")
        if self.placebo_control.control_name != "placebo_treatment":
            raise CausalDossierError("placebo_control must have control_name='placebo_treatment'")
        if self.pre_treatment_control.control_name != "pre_treatment_outcome":
            raise CausalDossierError(
                "pre_treatment_control must have control_name='pre_treatment_outcome'"
            )

        frozen_alts = dict(self.alternative_estimates)
        for k, est in frozen_alts.items():
            if not isinstance(est, GraphCausalEstimate):
                raise CausalDossierError("alternative_estimates values must be GraphCausalEstimate")
            if k != est.graph_id or k == self.primary_estimate.graph_id:
                raise CausalDossierError(f"inconsistent alternative_estimates key {k!r}")
        object.__setattr__(self, "alternative_estimates", MappingProxyType(frozen_alts))

        if self.magnitude_spread_across_graphs is not None:
            _check_finite(self.magnitude_spread_across_graphs, "magnitude_spread_across_graphs")
            if self.magnitude_spread_across_graphs < ZERO:
                raise CausalDossierError("magnitude_spread_across_graphs cannot be negative")

        identified_betas = [
            e.adjusted_estimate
            for e in (self.primary_estimate, *frozen_alts.values())
            if e.adjusted_estimate is not None
        ]
        if len(identified_betas) == 0:
            if self.magnitude_spread_across_graphs is not None or self.sign_changes_across_graphs:
                raise CausalDossierError(
                    "zero identified graphs require spread=None and sign_changes=False"
                )
        elif len(identified_betas) == 1:
            if self.magnitude_spread_across_graphs != ZERO or self.sign_changes_across_graphs:
                raise CausalDossierError(
                    "one identified graph requires spread=0 and sign_changes=False"
                )
        elif self.magnitude_spread_across_graphs is None:
            raise CausalDossierError(
                "multiple identified graphs require non-None magnitude_spread_across_graphs"
            )


def _find_backdoor_paths(
    graph: CausalGraph,
    treatment: str,
    outcome: str,
) -> tuple[tuple[str, ...], ...]:
    """Enumerate all simple undirected paths from treatment to outcome starting with T <- X."""
    edge_set = set(graph.edges)
    undirected: dict[str, list[str]] = {n: [] for n in graph.nodes}
    for u, v in graph.edges:
        undirected[u].append(v)
        undirected[v].append(u)

    parents_of_t = sorted(u for u, v in graph.edges if v == treatment)
    paths: list[tuple[str, ...]] = []

    def _dfs(cur: str, path: list[str], visited: set[str]) -> None:
        if cur == outcome:
            paths.append(tuple(path))
            return
        for nxt in sorted(undirected[cur]):
            if nxt not in visited:
                visited.add(nxt)
                path.append(nxt)
                _dfs(nxt, path, visited)
                path.pop()
                visited.remove(nxt)

    for parent in parents_of_t:
        if (parent, treatment) in edge_set:
            _dfs(parent, [treatment, parent], {treatment, parent})
    return tuple(paths)


def _path_is_blocked(
    graph: CausalGraph,
    path: tuple[str, ...],
    conditioning_set: set[str],
) -> bool:
    """Exact Pearl d-separation rule for one undirected path given conditioning_set."""
    edge_set = set(graph.edges)
    for idx in range(1, len(path) - 1):
        prev_n, mid_n, next_n = path[idx - 1], path[idx], path[idx + 1]
        is_collider = (prev_n, mid_n) in edge_set and (next_n, mid_n) in edge_set
        if is_collider:
            active_set = {mid_n} | graph.descendants(mid_n)
            if not (active_set & conditioning_set):
                return True
        else:
            if mid_n in conditioning_set:
                return True
    return False


def check_backdoor_identification(
    graph: CausalGraph,
    *,
    treatment: str,
    outcome: str,
    adjustment_set: Sequence[str],
) -> tuple[IdentificationStatus, tuple[tuple[str, ...], ...], str]:
    """Check whether ``adjustment_set`` validly identifies the causal effect via backdoor."""
    graph = CausalGraph.model_validate(graph)
    nodes = set(graph.nodes)
    unobserved = set(graph.unobserved_nodes)

    if treatment == outcome:
        return ("unidentified", (), "treatment and outcome must be distinct nodes")
    if treatment not in nodes:
        return ("unidentified", (), f"treatment {treatment!r} absent from graph")
    if outcome not in nodes:
        return ("unidentified", (), f"outcome {outcome!r} absent from graph")
    if treatment in unobserved:
        return ("unidentified", (), f"treatment {treatment!r} is unobserved in graph")
    if outcome in unobserved:
        return ("unidentified", (), f"outcome {outcome!r} is unobserved in graph")

    adj = set(adjustment_set)
    descendants = graph.descendants(treatment)

    for var in sorted(adj):
        if var not in nodes:
            return ("unidentified", (), f"adjustment variable {var!r} absent from graph")
        if var in unobserved:
            return ("unidentified", (), f"cannot condition on unobserved variable {var!r}")
        if var in (treatment, outcome):
            return ("unidentified", (), f"cannot condition on {var!r}")
        if var in descendants:
            return (
                "unidentified",
                (),
                f"cannot condition on post-treatment descendant {var!r} of {treatment!r}",
            )

    backdoor_paths = _find_backdoor_paths(graph, treatment, outcome)
    unblocked = tuple(p for p in backdoor_paths if not _path_is_blocked(graph, p, adj))
    if unblocked:
        return (
            "unidentified",
            unblocked,
            f"{len(unblocked)} unblocked backdoor path(s) remain under adjustment set "
            f"{sorted(adj)}",
        )
    return (
        "identified",
        (),
        f"all {len(backdoor_paths)} backdoor path(s) blocked by observed non-descendants "
        f"{sorted(adj)}",
    )


def _solve_linear_system(a_mat: list[list[Decimal]], b_vec: list[Decimal]) -> list[Decimal]:
    """Scale-invariant Gaussian elimination with partial pivoting on normalised equations."""
    n = len(b_vec)
    with localcontext(_CTX):
        aug = [[*row, b_vec[i]] for i, row in enumerate(a_mat)]
        for col in range(n):
            pivot_row = max(range(col, n), key=lambda r: abs(aug[r][col]))
            # Because input columns are unit L2-normalised, matrix entries have O(1) scale;
            # a pivot below 1e-18 reliably detects exact/near collinearity across all data scales.
            if abs(aug[pivot_row][col]) < _REL_PIVOT_TOL:
                raise CausalDossierError("collinear or zero-variance design matrix in OLS")
            if pivot_row != col:
                aug[col], aug[pivot_row] = aug[pivot_row], aug[col]
            piv = aug[col][col]
            for j in range(col, n + 1):
                aug[col][j] /= piv
            for r in range(n):
                if r == col:
                    continue
                factor = aug[r][col]
                if factor == ZERO:
                    continue
                for j in range(col, n + 1):
                    aug[r][j] -= factor * aug[col][j]
        return [aug[i][n] for i in range(n)]


def _ols_treatment_slope(
    y: Sequence[Decimal],
    treatment: Sequence[Decimal],
    controls: Sequence[Sequence[Decimal]],
) -> Decimal:
    """Mean-centered, L2-scaled OLS coefficient on ``treatment`` controlling for ``controls``."""
    n = len(y)
    k = 1 + len(controls)
    if n <= k + 1:
        raise CausalDossierError(
            f"insufficient observations ({n}) for {k + 1} regression parameters"
        )
    with localcontext(_CTX):
        n_dec = Decimal(n)
        y_mean = sum(y, ZERO) / n_dec
        y_c = [v - y_mean for v in y]

        raw_cols: list[Sequence[Decimal]] = [treatment, *controls]
        normed_cols: list[list[Decimal]] = []
        norms: list[Decimal] = []
        for col in raw_cols:
            mu = sum(col, ZERO) / n_dec
            centered = [v - mu for v in col]
            ss = sum((v * v for v in centered), ZERO)
            if ss == ZERO:
                raise CausalDossierError("collinear or zero-variance design matrix in OLS")
            norm = ss.sqrt()
            norms.append(norm)
            normed_cols.append([v / norm for v in centered])

        xtx: list[list[Decimal]] = [[ZERO] * k for _ in range(k)]
        xty: list[Decimal] = [ZERO] * k
        for i in range(k):
            ci = normed_cols[i]
            xty[i] = sum((ci[m] * y_c[m] for m in range(n)), ZERO)
            for j in range(i, k):
                cj = normed_cols[j]
                val = sum((ci[m] * cj[m] for m in range(n)), ZERO)
                xtx[i][j] = val
                xtx[j][i] = val
        beta_scaled = _solve_linear_system(xtx, xty)
        return beta_scaled[0] / norms[0]


def evaluate_causal_dossier(
    registration: CausalAnalysisRegistration,
    observations: Sequence[CausalObservation],
    *,
    evaluated_at: datetime,
    alternative_adjustment_sets: Mapping[str, Sequence[str]] = MappingProxyType({}),
) -> CausalDossierReport:
    """Evaluate a pre-registered causal dossier across primary/alternative graphs & controls."""
    registration = CausalAnalysisRegistration.model_validate(registration)
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise CausalDossierError("evaluated_at must be timezone-aware")
    eval_utc = evaluated_at.astimezone(UTC)
    if eval_utc < registration.registered_at:
        raise CausalDossierError(
            "analysis must be registered before inspecting evaluation results "
            "(evaluated_at < registered_at)"
        )
    if len(observations) < 3:
        raise CausalDossierError("at least 3 observations are required for causal evaluation")
    val_obs = [CausalObservation.model_validate(o) for o in observations]
    if len({o.obs_id for o in val_obs}) != len(val_obs):
        raise CausalDossierError("duplicate obs_id in observations")

    valid_alt_ids = {g.graph_id for g in registration.alternative_graphs}
    for gid, seq in alternative_adjustment_sets.items():
        if gid not in valid_alt_ids:
            raise CausalDossierError(
                f"alternative_adjustment_sets references unknown alternative graph {gid!r}"
            )
        if len(set(seq)) != len(seq):
            raise CausalDossierError(f"duplicate variable in alternative_adjustment_sets[{gid!r}]")

    def _extract_col(var: str) -> list[Decimal]:
        col: list[Decimal] = []
        for o in val_obs:
            if var not in o.values:
                raise CausalDossierError(
                    f"observation {o.obs_id!r} missing required variable {var!r}"
                )
            col.append(o.values[var])
        return col

    t_col = _extract_col(registration.treatment)
    y_col = _extract_col(registration.outcome)
    naive_beta = _ols_treatment_slope(y_col, t_col, ())

    def _eval_one_graph(graph: CausalGraph, adj_vars: tuple[str, ...]) -> GraphCausalEstimate:
        status, unblocked, rationale = check_backdoor_identification(
            graph,
            treatment=registration.treatment,
            outcome=registration.outcome,
            adjustment_set=adj_vars,
        )
        if status == "unidentified":
            return GraphCausalEstimate(
                graph_id=graph.graph_id,
                graph_version=graph.version,
                identification_status="unidentified",
                adjustment_set_used=None,
                unblocked_backdoor_paths=unblocked,
                naive_estimate=naive_beta,
                adjusted_estimate=None,
                sensitivity_low=None,
                sensitivity_high=None,
                sign_flips_under_sensitivity=None,
                rationale=rationale,
            )
        control_cols = [_extract_col(v) for v in adj_vars]
        adj_beta = _ols_treatment_slope(y_col, t_col, control_cols)
        with localcontext(_CTX):
            sens_lo = adj_beta - registration.sensitivity_bias_bound
            sens_hi = adj_beta + registration.sensitivity_bias_bound
            flips = _sign_of(sens_lo) != _sign_of(sens_hi)
        return GraphCausalEstimate(
            graph_id=graph.graph_id,
            graph_version=graph.version,
            identification_status="identified",
            adjustment_set_used=adj_vars,
            unblocked_backdoor_paths=(),
            naive_estimate=naive_beta,
            adjusted_estimate=adj_beta,
            sensitivity_low=sens_lo,
            sensitivity_high=sens_hi,
            sign_flips_under_sensitivity=flips,
            rationale=rationale,
        )

    primary_est = _eval_one_graph(registration.primary_graph, registration.proposed_adjustment_set)

    alt_estimates: dict[str, GraphCausalEstimate] = {}
    for alt_g in registration.alternative_graphs:
        alt_adj = tuple(
            alternative_adjustment_sets.get(alt_g.graph_id, registration.proposed_adjustment_set)
        )
        alt_estimates[alt_g.graph_id] = _eval_one_graph(alt_g, alt_adj)

    if primary_est.adjustment_set_used is not None:
        adj_for_controls = primary_est.adjustment_set_used
        ctrl_scope_note = f"controls={list(adj_for_controls)}"
    else:
        adj_for_controls = ()
        ctrl_scope_note = "unadjusted (primary graph unidentified)"
    ctrl_cols = [_extract_col(v) for v in adj_for_controls]

    if all(o.placebo_treatment is not None for o in val_obs):
        placebo_col = [o.placebo_treatment for o in val_obs if o.placebo_treatment is not None]
        p_beta = _ols_treatment_slope(y_col, placebo_col, ctrl_cols)
        with localcontext(_CTX):
            p_ok = abs(p_beta) <= registration.placebo_tolerance
        placebo_check = NegativeControlCheck(
            control_name="placebo_treatment",
            tested=True,
            passed=p_ok,
            estimated_effect=p_beta,
            tolerance=registration.placebo_tolerance,
            detail=(
                f"placebo effect within null tolerance ({ctrl_scope_note})"
                if p_ok
                else (
                    f"placebo effect {p_beta} exceeded tolerance "
                    f"{registration.placebo_tolerance} ({ctrl_scope_note})"
                )
            ),
        )
    else:
        placebo_check = NegativeControlCheck(
            control_name="placebo_treatment",
            tested=False,
            passed=None,
            estimated_effect=None,
            tolerance=registration.placebo_tolerance,
            detail="placebo_treatment column not supplied for all observations",
        )

    if all(o.pre_treatment_outcome is not None for o in val_obs):
        pre_y = [o.pre_treatment_outcome for o in val_obs if o.pre_treatment_outcome is not None]
        pre_beta = _ols_treatment_slope(pre_y, t_col, ctrl_cols)
        with localcontext(_CTX):
            pre_ok = abs(pre_beta) <= registration.pre_treatment_tolerance
        pre_check = NegativeControlCheck(
            control_name="pre_treatment_outcome",
            tested=True,
            passed=pre_ok,
            estimated_effect=pre_beta,
            tolerance=registration.pre_treatment_tolerance,
            detail=(
                f"pre-treatment outcome effect within null tolerance ({ctrl_scope_note})"
                if pre_ok
                else (
                    f"pre-treatment effect {pre_beta} exceeded tolerance "
                    f"{registration.pre_treatment_tolerance} ({ctrl_scope_note})"
                )
            ),
        )
    else:
        pre_check = NegativeControlCheck(
            control_name="pre_treatment_outcome",
            tested=False,
            passed=None,
            estimated_effect=None,
            tolerance=registration.pre_treatment_tolerance,
            detail="pre_treatment_outcome column not supplied for all observations",
        )

    identified_betas = [
        est.adjusted_estimate
        for est in (primary_est, *alt_estimates.values())
        if est.adjusted_estimate is not None
    ]
    with localcontext(_CTX):
        if len(identified_betas) >= 2:
            signs = {_sign_of(b) for b in identified_betas}
            sign_changes = len(signs) > 1
            spread: Decimal | None = max(identified_betas) - min(identified_betas)
        else:
            sign_changes = False
            spread = ZERO if len(identified_betas) == 1 else None

    residual_note = (
        "Passing backdoor checks and negative-control refutations supports robustness "
        "under the stated DAGs but cannot rule out unmeasured confounding outside the "
        "registered graph family; residual identification uncertainty remains explicit."
    )

    return CausalDossierReport(
        dossier_id=registration.dossier_id,
        registration_sha256=registration.registration_sha256,
        registered_at=registration.registered_at,
        evaluated_at=eval_utc,
        sample_size=len(val_obs),
        primary_estimate=primary_est,
        alternative_estimates=alt_estimates,
        placebo_control=placebo_check,
        pre_treatment_control=pre_check,
        sign_changes_across_graphs=sign_changes,
        magnitude_spread_across_graphs=spread,
        residual_identification_uncertainty=residual_note,
    )
