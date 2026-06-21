Now I have a comprehensive research picture. Here is the complete analysis.

---

## FULL RESEARCH-GROUNDED ANALYSIS OF MCP-QOS DOCUMENTS

---

### SECTION 1: FACTUAL VERIFICATION OF KEY CLAIMS

**"97 million monthly SDK downloads" — VERIFIED, with correction.**
The 97M figure is sourced from Anthropic's December 2025 ecosystem announcement and is accurate for that period. However it is already outdated. The April 2026 MCP Dev Summit keynote (April 2–3, 2026, New York) cited 110 million monthly downloads, stated by MCP co-creator David Soria Parra. The documents uniformly use 97M, which was accurate when written but should be updated to 110M for any submission written now.

**"13,000+ public MCP servers" — PARTIALLY VERIFIED, needs precision.**
The official MCP Registry API pulled on May 24, 2026 returned 9,652 latest server records, with the Anthropic December 2025 announcement citing 10,000+. An independent April 2026 census across all registries indexed 17,468 servers. The documents' "13,000" figure sits between these and is neither the most conservative nor the most accurate number. For a paper, use the verifiable source: Anthropic's December 2025 announcement (10,000+) cited directly, with a note that the May 2026 registry pull shows 9,652 official entries while broader ecosystem counts exceed 17,000.

**"One production incident: 20 out of 22 requests failed with just 20 simultaneous connections" — UNVERIFIED.**
Searched extensively. Could not find a sourced account of this specific incident. It appears in Docs 1, 2, and 4 as a motivating fact but has no citation. This is exactly the kind of statistic that reviewers will challenge. Do not include it without a verifiable source. If it came from an internal test or blog post, find and cite it. If not, remove it.

**"Median server passes 71% of tasks, top-decile clears 95%" — VERIFIED.**
This comes from a real study: digitalapplied.com published April 26, 2026, "100 MCP Servers Stress-Tested," covering 100 production MCP servers, 12,000 trials, 60,000 individual tool calls. The study tested concurrency levels from 1 to 32 simultaneous requests per server and measured pass/fail and latency at P50/P95/P99. This is a citable primary source. However, critically: this study measured pass/fail reliability at concurrency levels up to 32, not 100. It did not measure P99 degradation curves as a function of concurrent agent count in the way MCP-QoS proposes. The gap between "reliability study of individual servers" and "degradation curves under multi-agent concurrent load across all agents" remains real and unaddressed by this study. This is actually a stronger basis for the paper's novelty claim than the documents currently acknowledge.

**"MCP performance at scale is an open challenge" — VERIFIED from multiple primary sources.**
The official MCP ecosystem analysis from ChatForest states: "the protocol is not finished. Security tooling is maturing, performance at scale is an open challenge." The AI FOREST MCP guide states: "performance at scale is an open challenge." These are citable secondary sources that directly establish the research gap.

**Bifrost "11 microseconds of gateway overhead" — VERIFIED and correctly described.**
Bifrost's published benchmarks cite ~11µs gateway overhead at 5,000 RPS. The documents correctly characterize this as measuring gateway routing overhead only, not MCP server behavior under multi-agent load. This is an accurate differentiation. Bifrost is not peer-reviewed and addresses a different problem (gateway routing) from MCP-QoS (server-side QoS enforcement under concurrent load).

**Lasso Security adding "100-250ms latency overhead" — VERIFIED.**
Mintmcp.com's comparison article confirms Lasso adds 100-250ms due to deep security scanning. This is useful as a foil: commercial gateways trade latency for security, with no QoS framework.

---

### SECTION 2: COMPETITIVE LANDSCAPE — WHAT RESEARCH FOUND THAT THE DOCUMENTS MISSED OR UNDERWEIGHTED

**PROSERVE (arXiv 2512.12928, December 2025) — NOT IN THE DOCUMENTS, SIGNIFICANT THREAT.**
PROSERVE is a unified multi-priority LLM request scheduling framework that formalizes multi-priority scheduling as a service gain maximization problem. It explicitly addresses: (a) heterogeneous SLO requirements across concurrent requests, (b) inherent priority differences among clients (business-critical vs non-critical), and (c) unified two-tier scheduling for SLO attainment. It shows 35% system gain improvement and 52% SLO attainment improvement. Published December 2025, not in any of the four documents.

This is a meaningful competitive threat because it directly formalizes the same problem structure MCP-QoS addresses — multi-priority clients with different SLO requirements — but at the LLM inference layer. The MCP-QoS differentiation (protocol layer vs GPU layer) still applies, but PROSERVE should be in the related work section. More importantly, a reviewer who knows PROSERVE will ask: "How is your formal model different from PROSERVE's service gain maximization formulation?" You need an answer prepared.

**SLO-Aware Scheduling for LLM Inferences (arXiv 2504.14966) — IN DOC 3 BUT UNDERDEVELOPED.**
Doc 3 cites this correctly. But the full picture: this paper treats each request as having a distinct SLO and schedules accordingly, showing improved SLO attainment and reduced average latency. The differentiation from MCP-QoS is layer (GPU inference vs tool protocol). This needs more explicit treatment.

**Multi-Stage Flow Scheduling (arXiv 2603.17456, March 2026) — NOT IN DOCUMENTS.**
Introduces MFS for LLM serving that dynamically promotes task precedence as effective laxity diminishes. Prioritizes flows with less laxity while preventing requests with loose SLOs from prematurely consuming network bandwidth. Implemented as a pluggable module in vLLM. March 2026 — very recent. Same layer differentiation applies, but shows the field is moving fast on SLO-aware scheduling.

**FairBatching (arXiv 2510.14392) — IN DOC 3, correctly handled.**
Doc 3 treats this appropriately. Fairness-aware batch formation for LLM inference at the token generation layer.

**"Scheduling the Unschedulable" (arXiv 2604.06970, April 2026) — DOCUMENTS MISCHARACTERIZE IT.**
The documents describe this as using WFQ showing "+32% P90 improvement." The actual paper is more nuanced and more threatening. It uses adaptive DRR (Deficit Round Robin), not WFQ specifically. The architecture decomposes client-side scheduling into three layers: allocation (inter-class share via adaptive DRR), ordering (intra-class sequencing with feasible-set scoring), and overload control (admit/defer/reject on a cost ladder). It operates against a black-box LLM API — meaning it does not need server access, exactly as a proxy would not need server access. The client-side scheduling framing is architecturally closer to MCP-QoS than the documents acknowledge. The paper achieves 100% deadline satisfaction under congestion. The differentiation (LLM prompt requests vs MCP tool calls) remains valid, but this paper is more dangerous than the documents treat it.

**The TM Dev Lab Multi-Language MCP Server Performance Benchmark — DIRECTLY RELEVANT, NOT IN DOCUMENTS.**
Published February 2026 (with a v2 in the same month), this benchmark tested Java, Go, Node.js, and Python MCP servers with 3.9 million requests. It measured P50, P90, P95, P99 latencies by language implementation, concurrency effects, and throughput. Key finding: Python achieved only 18% the throughput of Java/Go implementations. Java and Go demonstrated "exceptional p50/p90 performance with sub-millisecond medians."

This benchmark is the most direct threat to Contribution 1's novelty claim. It already published language-specific latency data for MCP servers under load. However, it benchmarked single-server throughput by implementation language, not multi-agent concurrent load with different agent types, not P99 degradation curves as N scales from 1 to 100, and not latency decomposition by component. The gap remains but is narrower than the documents claim with their "first published data" framing. The paper must position explicitly relative to TM Dev Lab.

**The 100 MCP Server Reliability Study (digitalapplied.com, April 2026) — IN DOCS BUT UNDEREXPLOITED.**
This is the most useful empirical prior and the documents use it mainly for the 71% pass rate statistic. More useful facts from it: it measured six concurrency levels (1, 2, 4, 8, 16, 32), captured latency at three percentiles per tool per concurrency level across 100 servers, and found the gap between 38% and 95% servers is structural. This study should be cited to establish: (a) the ecosystem has reliability problems at low concurrency (≤32), which motivates studying high concurrency (50-100), and (b) previous work measured pass/fail at low concurrency but not P99 degradation curves at high concurrency with mixed agent types.

**MCPMark (mcpmark.ai) — APPEARS IN SOME DOCUMENTS BRIEFLY, NEEDS EXAMINATION.**
MCPMark is described as "a comprehensive, stress-testing MCP benchmark and collection of diverse, verifiable tasks." It is live. If MCPMark already benchmarks MCP server performance under load, Contribution 1 faces a threat. The documents need to explicitly check whether MCPMark measures P99 latency under concurrent multi-agent load with different agent tiers, or whether it measures task accuracy (like most agent benchmarks). Based on the description ("verifiable tasks designed to evaluate model and agent capabilities"), it appears to be a capability benchmark, not a performance/latency benchmark. Confirm before finalizing the paper.

---

### SECTION 3: THE STATELESS SPEC CHANGE — CRITICAL FINDING THE DOCUMENTS COMPLETELY MISS

**The MCP 2026-07-28 specification release candidate was locked on May 21, 2026.** This is the largest MCP protocol revision since launch and it has direct, material consequences for MCP-QoS that none of the four documents address.

The key change: **the Mcp-Session-Id header and protocol-level session concept are removed entirely.** Every MCP request now carries all necessary context inline. Any server instance can handle any request. The rationale is exactly horizontal scaling — the old stateful model forced sticky sessions, shared session stores, or deep packet inspection at gateways.

This creates three specific problems for the MCP-QoS design as specified:

**Problem 1: The proxy's agent classifier is broken by the new spec.**
The classifier in all four documents uses `X-MCP-Session-ID` to identify which agent a request belongs to, looking up tier (interactive/batch/background) from a Redis session store. In the new stateless spec, the `Mcp-Session-Id` header is removed. Sessions no longer exist at the protocol layer. The classifier as designed cannot work against 2026-07-28 compliant servers and clients.

The documents need to address this. Options: (a) use a different identifier — the new spec allows custom headers, so `X-MCP-Agent-Tier` or similar can still be added; (b) use the new `Mcp-Method` and `Mcp-Name` headers for classification; (c) infer tier from call pattern (ML-based, mentioned in future work but not implemented). The proxy's core architecture needs to be re-evaluated against the new spec.

**Problem 2: The "no server modification" claim needs re-evaluation.**
The July 28 spec finalizes on the day before typical ICPE October submission deadlines. By the time the paper is submitted, the new spec will be the standard. If MCP-QoS is evaluated against the 2025-11-25 spec (stateful, session-based), a reviewer will correctly ask: "Does this work on current MCP deployments?" The answer would be "the spec has changed." The paper must either target the new stateless spec or explicitly scope to the previous spec with a discussion of migration.

**Problem 3: The stateless spec is an opportunity, not only a threat.**
Stateless MCP servers can now run behind plain round-robin load balancers. This means a QoS proxy can sit between agents and multiple MCP server instances without the sticky-session problem. The proxy becomes easier to deploy horizontally. The WFQ scheduler can now actually route to any instance without session affinity constraints. This strengthens the proxy's deployability claim if redesigned around the stateless model.

The paper should frame the stateless transition as context: "The July 2026 spec transition to stateless MCP, while enabling horizontal scaling, removes protocol-level session tracking — making application-level QoS enforcement via a transparent proxy even more critical, as the server itself has no mechanism to distinguish or prioritize agent tiers."

---

### SECTION 4: THE COMMERCIAL GATEWAY LANDSCAPE — MORE COMPETITIVE THAN DOCUMENTS CLAIM

The documents treat commercial gateways (Lasso, Cloudflare, Bifrost, Apigene) dismissively as "basic rate limiting." The actual state is more nuanced.

**Bifrost** has: sub-3ms overhead, Prometheus metrics, OpenTelemetry distributed tracing, per-tool cost tracking, virtual keys with per-key tool filtering, per-request tool filtering, budget management, and rate limits. Notably it functions as both MCP client and server simultaneously. It does not have: priority queuing by agent tier, WFQ scheduling, adaptive throttling, formal SLO definitions, or peer-reviewed evaluation.

**Cloudflare MCP Server Portals** centralize MCP servers behind a single URL with authentication, caching, and rate limiting built on Cloudflare's edge infrastructure.

**Lasso** adds 100-250ms overhead for security scanning — useful as a foil showing that the community trades latency for security with no formal QoS framework.

**Portkey** claims 1,600+ LLM connections plus MCP gateway capabilities.

**Kong** has API-to-MCP conversion, transforming existing APIs into agent-accessible tools.

The honest assessment: the commercial gateway space has more sophistication than the documents acknowledge, but still has zero priority queuing, zero formal SLO definitions, and zero academic peer review. The documents' claim that these gateways provide "no P99 SLO enforcement, no priority queuing, no adaptive throttling" is accurate. The differentiation holds but needs to be stated more carefully — acknowledging that Bifrost in particular is not a toy, just a different scope.

---

### SECTION 5: JUSTITIA — DEEPER ANALYSIS

Justitia (arXiv 2510.17015) is more directly competitive than the documents acknowledge. Its architecture: virtual-time based fair queuing for task-parallel LLM agents, implemented atop vLLM. It proves bounded worst-case delay (the same Parekh-Gallager-adjacent bound the MCP-QoS paper wants to use). It achieves 57.5% reduction in average completion time versus VTC (state-of-art fair scheduler).

The key distinction is implementation layer: Justitia schedules individual LLM inference tasks within a GPU server. MCP-QoS schedules tool call requests at the protocol/proxy layer. These are orthogonal. A full agent serving stack would use both: Justitia inside the LLM inference cluster, MCP-QoS at the tool protocol layer.

However, the theoretical contribution of MCP-QoS (apply WFQ with Parekh-Gallager bounds) is exactly what Justitia also does. The novelty of the formal model is now specifically in the MCP domain application and the session-composition extension, not the underlying mathematical approach. The paper must be completely explicit about this: "Justitia applies WFQ to LLM inference scheduling within GPU clusters. We apply the same theoretical framework at the tool protocol layer, introducing the concept of session-level SLO composition that is absent from Justitia's request-level model."

---

### SECTION 6: VENUE AND TIMELINE ASSESSMENT — UPDATED WITH REAL DATA

**ICPE 2026 was held May 5–9, 2025 in Toronto.** The ICPE 2026 listing shows it deals with "autonomous, resilient, adaptive and agentic systems and applications" as explicit application domains — this is a strong fit signal. ICPE 2027 timing is not yet published, but historically ICPE has October/November submission deadlines for a spring conference.

The 7-month timeline (submitting October 2026) is aggressive given the stateless spec transition happening right now (July 28, 2026 finalization). The implementation needs to be re-evaluated against the new spec within the first month, which was not in the original plan. Realistically the timeline becomes 8-9 months.

---

### SECTION 7: IMPLEMENTATION ANALYSIS — NEW FINDINGS

**The DRR vs WFQ gap is confirmed as a real problem.**
"Scheduling the Unschedulable" uses adaptive DRR explicitly. Justitia uses virtual-time fair queuing. The documents describe the WFQ implementation as "deficit round-robin approximation of WFQ" in one place. DRR and WFQ have different theoretical properties. Parekh-Gallager bounds apply to WFQ, not to DRR. If the implementation is DRR and the formal model uses Parekh-Gallager, the paper will fail Experiment 6 (model validation) unless this is explicitly reconciled. Either implement true WFQ or use DRR's own delay bounds (which are weaker and less elegant than Parekh-Gallager).

**FastAPI + Redis overhead under high concurrency is an open question.**
The TM Dev Lab benchmark found Python MCP servers achieve only 18% the throughput of Java/Go implementations. A FastAPI proxy in front of any MCP server adds Python-layer overhead. At 100 concurrent agents, the Python async event loop and Redis round-trip time could push proxy overhead well above the 5ms target. The documents claim "under 5ms P99 proxy overhead" but this is a prediction, not a measured result. Month 2 of the timeline (proxy overhead measurement) is the critical test.

**The `X-MCP-Session-ID` header in the proxy design is custom, not standard.**
The MCP spec as of 2025-11-25 used `Mcp-Session-Id` (lowercase, different casing). The proxy design uses `X-MCP-Session-ID`. These are different headers. Under the new July 2026 spec, `Mcp-Session-Id` is removed entirely. The classifier design needs to be re-architected. The simplest fix for the stateless spec: use a custom application-layer header (`X-Agent-Priority-Tier: interactive|batch|background`) that agent frameworks inject when starting sessions. This requires client-side changes — the "no server modification" claim holds but the "no client modification" claim does not. This should be stated explicitly.

---

### SECTION 8: NOVELTY RANKING — UPDATED WITH RESEARCH

**Very strong (survive any peer review):**
- P99 degradation curves as N scales from 1 to 100 concurrent agents — confirmed not published, TM Dev Lab only goes to implied single-server throughput, 100-server study only goes to 32 concurrency
- Per-component latency decomposition (serialization / queue / execution / parsing) — confirmed not published anywhere found
- Session-level SLO composition for sequential tool calls — not in AgentSLA, not in PROSERVE, novel

**Strong but requires precise positioning:**
- Formal SLO model for MCP tool providers — AgentSLA provides vocabulary, PROSERVE provides formal priority scheduling at different layer; the MCP-specific formalization with session composition is novel
- Three-tier dynamic session-context-aware classification — concept not found in any related work; closest is PROSERVE's client-priority model but that is static

**Moderate (needs careful framing, not novel mechanisms):**
- WFQ implementation with Parekh-Gallager bounds — Justitia did this at GPU layer; claim is domain application only
- Adaptive throttling — standard control theory; claim is domain application only
- Transparent proxy with no server modification — practically useful, not academically novel as a concept

**Weak (do not claim):**
- Token bucket rate limiting — completely standard
- Priority queuing concept — completely standard
- Prometheus/Grafana observability — completely standard

---

### SECTION 9: RISK ASSESSMENT — UPDATED PRIORITIES

**Risk 1 (CRITICAL, NOT IN DOCUMENTS): MCP July 2026 spec breaks the proxy design.**
The stateless transition removes `Mcp-Session-Id`. The classifier as designed does not work with July 28 compliant deployments. This needs to be addressed immediately, before any implementation begins. It is the highest-priority technical risk and was completely absent from all four documents' risk sections.

**Risk 2 (HIGH): "20 out of 22 failures at 20 connections" is uncited.**
This specific incident is used repeatedly as a key motivating fact in Docs 2 and 4. If a reviewer asks for the source and there is none, it damages credibility. Either find a citation or remove it.

**Risk 3 (HIGH): TM Dev Lab benchmark narrows the Contribution 1 novelty gap.**
The February 2026 multi-language MCP benchmark already published performance data under load. The paper must explicitly differentiate: TM Dev Lab measured single-server throughput by implementation language; MCP-QoS measures multi-agent P99 degradation curves with mixed tier workloads. The differentiation is real but must be stated explicitly in the paper.

**Risk 4 (MEDIUM): PROSERVE needs to be in the paper.**
It is the closest formal competitor to the SLO model and was missed entirely. Add it to related work now.

**Risk 5 (MEDIUM): "97M downloads" is outdated.**
Use 110M (April 2026 keynote) with proper citation to the Dev Summit announcement.

**Risk 6 (LOW): DRR vs WFQ theoretical mismatch.**
As analyzed above. Solvable by implementing true WFQ or using DRR bounds. Catch it before the paper is written.

**Risk 7 (LOW, correctly identified in docs): Parekh-Gallager model accuracy.**
The fluid model may not accurately predict real P99 under bursty agent workloads. Experiment 6 tests this. If model error > 30%, provide an empirical correction factor. Already handled in the documents' risk section.

---

### SECTION 10: WHAT TO DO IN THE NEXT 30 DAYS

In priority order based on the research findings:

First, read the July 2026 MCP spec release candidate (blog.modelcontextprotocol.io) and redesign the classifier component to work without `Mcp-Session-Id`. The simplest valid approach: require agents to inject a custom `X-MCP-Tier` header, and fall back to a call-rate-based classifier for agents that do not cooperate.

Second, read PROSERVE (arXiv 2512.12928) fully and write two paragraphs differentiating MCP-QoS from it. Add it to the related work section.

Third, read the TM Dev Lab multi-language benchmark (tmdevlab.com/mcp-server-performance-benchmark.html) and add it to the paper's related work. Explicitly state what MCP-QoS measures that this benchmark does not.

Fourth, find a source for the "20 of 22 requests failed at 20 connections" claim or remove it. The 100-server reliability study from digitalapplied.com is a verified citable alternative.

Fifth, update all statistics: 110M downloads (April 2026 keynote), 10,000+ official registry entries (Anthropic December 2025), 17,468 across all registries (April 2026 census).

Sixth, decide: does the paper target the 2025-11-25 spec or the 2026-07-28 spec? This determines whether session-based classification is the design or whether stateless classification is required. The stateless design is harder but is the right production target. Scoping to 2025-11-25 is academically valid but requires explicit statement and a forward-looking section on 2026-07-28 migration.

Seventh, resolve the DRR vs WFQ implementation choice before writing any formal model sections.

The core research project is well-conceived, the gap is real and verified, and the three-contribution structure is sound. The July 2026 spec transition is the single most significant update to incorporate — the documents were written before that release candidate was published, and it changes the technical design in ways that must be addressed before implementation begins.
