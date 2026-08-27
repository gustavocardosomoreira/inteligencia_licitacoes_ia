# ADR-011: Assemble Maestro context from a complete directory and focused detail

`status`: `ACCEPTED`

Every Maestro turn receives a compact, decision-useful directory of all workspace candidates and statistics; complete items, file manifests, cached evidence, and relevant memory are loaded in a Focus Packet only for explicitly referenced, UI-prioritized, or autonomously selected candidates. Heavy file reading runs through focused tools or child trajectories that return structured findings. Eagerly injecting all candidate details was rejected because a measured 200-candidate workspace grew from about 36.6k tokens for complete card metadata to about 890.6k for cached items and 1.15M for raw candidate JSON, leaving poor working headroom even on million-token models. The chosen design preserves broad awareness and autonomous navigation without making raw documents part of durable chat history.
