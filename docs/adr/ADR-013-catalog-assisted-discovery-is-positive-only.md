# ADR-013: Catalog-assisted discovery is a positive-only search lane

`status`: `ACCEPTED`

CATMAT/CATSER signals are evaluated item by item inside Pesquisa de Preços and Benchmarking rather than creating a third workspace mode. Exact, label-consistent codes may add a candidate to the discovery union or raise its focus priority; related codes are weaker positive signals, while missing, generic, conflicting, or different codes never exclude or penalize a candidate and never establish comparability. This deliberately sacrifices the apparent precision of a strict catalog filter because catalog miscoding and generic codes are common, especially for integrated and complex scopes. A reversible UI lens may temporarily show exact matches, while Maestro retains awareness of the full directory and semantic comparison remains authoritative.
