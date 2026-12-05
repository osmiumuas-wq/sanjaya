# pykiteconnect 5.2.2 — review only

Purpose: future official broker transport within the dedicated execution service.
The package is `kiteconnect`; exact commit and verified wheel/source digests are in
`pin.json`. Top-level MIT licence and copyright are retained in `upstream-LICENSE`
and `licenses__LICENSE`. No standalone upstream root NOTICE was present.

Reviewed source: [connect.py at the pin](https://github.com/zerodha/pykiteconnect/blob/2f67c46ead6864425744abe5ec386979ee39c69f/kiteconnect/connect.py)
and [ticker.py](https://github.com/zerodha/pykiteconnect/blob/2f67c46ead6864425744abe5ec386979ee39c69f/kiteconnect/ticker.py).
The REST root is `https://api.kite.trade`, manual login URL is
`https://kite.zerodha.com/connect/login`, and ticker root is `wss://ws.kite.trade`.
Custom roots/proxies are possible, so an eventual adapter needs an enforced endpoint
allowlist. `connect.py` lines 952–974 log request headers/parameters and response
contents in debug mode. `ticker.py` constructs a connection URL from app/session
credentials. Debug must stay disabled; all error and library output paths need
synthetic-secret tests in the actual execution process.

The unrestricted client includes place/modify/cancel operations, margin/derivative
capabilities and other excluded paths. It is **not installed, wrapped as an agent
tool, imported or executed** by this review. A future integration must expose only
the constitution-permitted execution-service interface downstream of decision
engine, Risk Kernel and veto window, and remain A0/A1 until signed promotion. No
login, password, PIN or TOTP automation is permitted. No credentials were supplied.

Transitive result: 25 exact packages in `requirements-linux.txt`, including the
upstream `autobahn[twisted]==19.11.2` requirement. Its age requires an advisory and
compatibility review; no vulnerability-free assertion is made. The full declared
metadata inventory includes certifi's MPL-2.0 declaration. Bundled native components
and compatibility have not been admitted merely because the root licence is MIT.

Fixture results: primary wheel digest verified; source/tag identity recorded;
wheel-only dependency resolution passed; static outbound/logging/order surfaces
inspected. No upstream broker tests or network methods ran. Required before use:
offline synthetic transport tests, secret-safe request/response failures, rejection
of excluded products and direct order access, reconciliation/retry/idempotency tests,
exact transitive notices and security review. These belong to the execution-service
delivery and promotion gates; review metadata cannot substitute for them.

Upgrade owner: current shared-checkout maintainer. Rollback: keep candidate absent
from the root lock; revert the reviewed pin/evidence together. No runtime is admitted.
