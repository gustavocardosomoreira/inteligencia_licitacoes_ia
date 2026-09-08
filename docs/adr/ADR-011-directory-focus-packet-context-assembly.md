# ADR-011: Assemble Maestro context from a complete directory and focused detail

`status`: `ACCEPTED`

`refined`: `2026-09-08`

Every Maestro turn receives a compact, decision-useful directory of all workspace candidates and statistics; complete items, file manifests, cached evidence, and relevant memory are loaded in a Focus Packet only for explicitly referenced, UI-prioritized, or autonomously selected candidates. Heavy file reading runs through focused tools or child trajectories that return structured findings. Eagerly injecting all candidate details was rejected because a measured 200-candidate workspace grew from about 36.6k tokens for complete card metadata to about 890.6k for cached items and 1.15M for raw candidate JSON, leaving poor working headroom even on million-token models. The chosen design preserves broad awareness and autonomous navigation without making raw documents part of durable chat history.

## 2026-09-08 refinement: one dossier, bounded projections

Focused candidate detail is assembled once as a canonical Candidate Dossier. The Focus Packet and `obter_detalhes_candidato` are projections of that dossier: they may use shapes suited to their callers, but they share facts, freshness, file identities, archive state, and partial-failure semantics. Parallel hydration paths were rejected because they allow the agent tool and automatic context to disagree about the same candidate.

Candidate focus automatically materializes remote ZIP, RAR, and 7z files for metadata-only manifest indexing. This does not read ordinary PDFs or extract archive-member contents. The initial configurable operational safeguards are 200 MiB compressed per archive and 500 MiB downloaded across one focused candidate. These are safety limits rather than relevance thresholds; the proposed 5 MiB/20 MiB download tiers were rejected because network transfer size is not the principal constraint on model context.

The complete persisted archive manifest and the model projection are separate. Indexing initially retains up to 10,000 members or 5 MiB of manifest metadata, while the Focus Packet and tool projection expose at most 100 archive-member records across the candidate and remain subject to a serialized-context budget. The bounded projection includes aggregate counts, directory/type summaries, truncation state, and decision-relevant members. Larger manifests remain available through focused paginated and filtered queries. Prefetching archive bytes for candidates ahead of the current focus was rejected because list position is not a reliable expression of user or Maestro intent.
