# Docling 2.156.0 — review only

Purpose: future isolated document extraction, preserving page/table coordinates,
units and reading order for licensed filings. The MIT source licence is retained
in `upstream-LICENSE`. The `docling` wheel is a thin package depending on
`docling-slim[standard]==2.156.0`; the implementation wheel was separately downloaded,
hash-verified and its licence retained in `slim-licenses__LICENSE` with identity in
`module-artifact.json`. No standalone source-root NOTICE was present.

Reviewed source: [pipeline options](https://github.com/docling-project/docling/blob/24b03bbd75eedc45e1213310b076401fe5dd40dd/docling/datamodel/pipeline_options.py),
[Hugging Face downloads](https://github.com/docling-project/docling/blob/24b03bbd75eedc45e1213310b076401fe5dd40dd/docling/models/utils/hf_model_download.py)
and [converter](https://github.com/docling-project/docling/blob/24b03bbd75eedc45e1213310b076401fe5dd40dd/docling/document_converter.py).
Remote-service and external-plugin options exist; local artifact paths can be
specified. The model helper calls `huggingface_hub.snapshot_download`. Conversion
also accepts URL inputs. Setting remote-service options false alone is not proof
of offline operation: an eventual worker needs network denial, local inputs and a
complete, separately pinned model cache. No model/service credentials are permitted
for the proposed offline worker; no model weights or documents were downloaded.

The default Linux/Python 3.12 closure resolves 127 packages. It includes torch,
torchvision, CUDA/NVIDIA packages (some declaring NVIDIA proprietary terms),
pypdfium2's native/dependency notices, certifi MPL and tqdm's MPL/MIT declaration.
**This closure is not admitted under the project's permissive-code rules.** A
reviewed CPU/minimal profile may be considered later, but none has been substituted
or claimed to work here. Model weights have their own licences/digests and remain
unselected. Native binaries, external parsers and OCR engines need independent
notice/provenance review.

Fixture results: both package wheel hashes verified; source commit recorded;
wheel-only metadata resolution passed; download/configuration surfaces inspected.
No document conversion ran. Before admission: exact model/native artifacts and
licences, resource/time limits, offline-empty-cache failure, blocked URL/redirect
and plugin tests, and the licensed Indian filing gold set with coordinates, units,
reading order and revision fixtures (30.4). T1.1–T1.3 supply the extraction adapter
and lawful corpus. No empirical extraction accuracy is claimed.

Upgrade owner: current shared-checkout maintainer. Rollback: retain no runtime
installation; revert pin, auxiliary implementation pin and closure evidence together.
