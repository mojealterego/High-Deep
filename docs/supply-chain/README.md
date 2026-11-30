# G03 — supply-chain evidence (2026-11-30 UTC)

This is a static audit of the immutable revisions in inventory.json and
hf-inventory.json, not a certification of an installed runtime. No upstream
code, package installation, model weights or build scripts were executed.

- All 160 pinned source trees were fetched, recursively, from GitHub and
  Hugging Face. 965 selected text files were checked against upstream Git
  blob SHA-1 and recorded with SHA-256. Selection covers recognized license,
  notice, dependency declaration and lockfile names, plus Hub README files.
  Nested Gitlinks are recorded but their contents were not recursively audited.
- Root license signatures are conservative text matches, not conclusions
  about redistribution rights. 102 repositories had at least one recognized
  nonempty root license signature; 58 did not. Separate model and code license
  evidence is preserved by path. Hub license tags are catalog metadata only.
- Exact-version extraction covers simple Python requirement pins, Cargo and uv
  registry package records, pnpm v9 package keys and npm v2/v3 lock records.
  It is a deliberately conservative static extractor, not a general package
  resolver. Dynamic setup scripts, environment markers, optional extras,
  arbitrary manifest constraints and nested submodules are not resolved.
- 3,182 unique ecosystem/name/version tuples were submitted to the OSV
  querybatch API. 109 had at least one advisory match, across 564 distinct
  advisory IDs; IDs may alias the same vulnerability. Matches do not prove
  exploitability of HIGH-DEEP. Unresolved declarations: 217 in the parsed
  formats alone. Other manifest formats are retained as evidence, not counted
  as solved. See summary.json for the query timestamp and counts.
- The core AST import inventory found no non-stdlib static imports.
  Optional subprocess runtimes (including PyTorch), native system libraries,
  Python interpreter vulnerabilities and dynamically loaded code need separate
  evidence. No resolved production runtime SBOM is asserted.

## Files

* summary.json — compact counts and scan timestamp.
* {github,models,datasets,spaces}-evidence.json[.gz] — source paths, pinned
  revisions, blob hashes, file sizes, license evidence and nested Gitlinks.
* {pypi,npm,cargo}-osv.json[.gz] — exact versions, origins and advisory IDs.
* source-catalog.cdx.json — source-identity CycloneDX 1.6 inventory.
* exact-pins.cdx.json.gz — exact-version CycloneDX 1.6 component inventory;
  not a resolved deployment graph.
* core-imports.json — static Python core import evidence.

Large JSON artifacts use deterministic gzip compression; decompress with
`python3 -m gzip -d FILE.json.gz` on a local copy, or use gzip.open.
Original source licenses remain at their pinned upstream revisions.

## Disposition

Keep unreviewed upstream projects as pinned references, not executable or
redistributed dependencies. Do not automatically upgrade pinned upstream
projects or install affected packages. G03 remains OPEN: resolve per-target
dependency graphs and locks, review license gaps, audit nested Gitlinks and
native dependencies, and remediate or document the disposition of findings
before release. This is not an external-audit dependency or a skipped test.
