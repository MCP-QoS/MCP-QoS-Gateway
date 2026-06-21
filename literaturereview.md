# Executive Summary

We reviewed ten key sources on MCP (Model Context Protocol) and QoS-related technologies, synthesizing their problem statements, approaches, findings, and relevance to MCP-QoS. The **MCP survey** [54] provides a high-level overview of MCP’s architecture (client–server, JSON-RPC, resource/tool schemas) and highlights challenges like security and low-latency requirements【55†L43-L44】【54†L351-L359】. **AgentSLA** [11] formulates an SLA framework for AI agents: it extends ISO/IEC 25010 with new characteristics (e.g. Autonomy, Sustainability) and introduces a JSON-based DSL for SLOs (e.g. “response time < 50 ms”)【11†L180-L188】【14†L165-L174】. **Agoran** [52] presents a multi-agent marketplace for 6G RAN slicing: three agent branches (Legislative, Executive, Judicial) negotiate slice allocations. In a 5G testbed, it yields a 37% eMBB throughput gain, 73% URLLC latency reduction, and 8.3% PRB saving over a static baseline【52†L69-L72】【52†L57-L64】. **Enterprise-Grade Security for MCP** [19] systematically models MCP threats (e.g. *tool poisoning*, *resource exhaustion/DoS*, data exfiltration) and proposes defense strategies【19†L317-L323】. **From Language to Action** [22] builds a *Task2MCP* benchmark mapping development tasks to MCP servers and a recommendation model (T2MRec) that combines semantic retrieval, structural filtering, and LLM re-ranking; T2MRec outperforms baselines on recall/precision/NDCG【22†L44-L52】【22†L58-L63】. **Adaptive Transport Survey** [27][28] is a broad literature survey on context-aware networks. It identifies that traditional transport protocols (TCP, QUIC, etc.) are reaching their limits, and that MCP’s JSON-RPC and session model enable richer cross-layer context. It notes that strict QoS (latency bounds) can conflict with fairness and resource utilization【28†L47-L52】【27†L98-L107】. **MCP-based Internet of Experts (IoX)** [32][33] shows how MCP can integrate specialized “expert” models (for wireless attributes) into LLM agents. In experiments, the LLM+MCP approach improved wireless classification accuracy by ~40–50% vs. LLM alone【32†L63-L67】. **NetMCP** [40] introduces a network-aware MCP platform with a benchmark of 5 network states; it proposes SONAR, a routing algorithm that optimizes both semantic relevance and network QoS. SONAR significantly improves task success rate and reduces completion time compared to semantic-only selection【40†L39-L47】. **Agentic QA for 6G** [50] proposes an intent-driven orchestration with test-driven SLA compliance: agents iteratively refine user intents into formal specifications, automatically derive SLO tests (via TM Forum models) before provisioning, and continuously verify compliance. It emphasizes deriving SLO/SLA tests from intent【50†L233-L242】【50†L383-L392】. Overall, these works cover MCP architecture, agent SLAs, security, tool recommendation, adaptive networking, and 6G orchestration. However, **none explicitly address multi-agent congestion control, strict latency guarantees (P95/P99), fairness scheduling, or adaptive enforcement mechanisms in an MCP setting**, which motivates further work on MCP-QoS.

# Paper Summaries

- **“A Survey of the Model Context Protocol (MCP)” (Singh *et al.*, 2025)**【54†L351-L359】【55†L43-L44】 – This preprint surveys MCP’s design and ecosystem. It describes MCP’s *client–server architecture* (persistent sessions, JSON-RPC messages), *resource/prompt/tool schemas*, and *transports* (currently Stdio for local use and HTTP/SSE for streaming)【54†L351-L359】. It benchmarks MCP against fragmented API solutions and notes challenges in *interoperability*, *security*, and *performance*. The authors highlight the need for **low-latency, scalable interactions** but note that quantitative performance data are lacking【55†L43-L44】. Results are conceptual; no experiments are reported. Limitations include the early stage of MCP deployments and a lack of empirical evaluation. Relevance: provides foundational context on MCP’s goals, transport options, and security practices (e.g. **access control and encryption are required to mitigate tool misuse**【55†L43-L44】), but does not address QoS scheduling or multi-agent load.

- **“AgentSLA: Towards a Service Level Agreement for AI Agents” (Louimi *et al.*, 2025)**【11†L180-L188】【14†L165-L174】 – This paper tackles the problem of **defining and enforcing SLAs/SLOs for autonomous AI services**. It proposes an AI-agent-specific quality model (an extension of ISO/IEC 25010) adding categories like *Autonomy*, *Sustainability*, *OutputProperties* and *Trustworthiness*. For example, *Efficiency* is characterized by response-time, throughput, and compute cost, and they give an example SLO “response time < 50 ms” for a code-search agent【11†L180-L188】【14†L165-L174】. They introduce a JSON-based DSL (“AgentSLA”) to specify SLAs over these metrics and built a Python parser. No user study or deployment is shown; the evaluation is conceptual (e.g. listing core metrics in an appendix). The limitations are that many AI-specific metrics (creativity, diversity, etc.) have no agreed definitions yet, and there is no experimental validation. Relevance: *highly relevant* for formalizing SLO definitions (e.g. latency, accuracy, throughput) and indicates which metrics matter in agentic contexts, but it does not address runtime enforcement or QoS under contention.

- **“Agoran: An Agentic Open Marketplace for 6G RAN Automation” (Chatzistefanidis *et al.*, 2025)**【52†L57-L64】【52†L69-L72】 – Agoran addresses network slicing in 6G by involving multiple stakeholders through AI agents. They design a three-branch architecture: (i) *Legislative* branch (LLMs answer compliance/QoS queries); (ii) *Executive* branch (maintains situational DB of network status); (iii) *Judicial* branch (computes a trust score for agent proposals, penalizes malicious behavior). Each stakeholder has an agent negotiating slice parameters with a mediator agent. A Pareto-optimal multi-objective optimizer generates feasible offers in one negotiation round. In experiments on a private 5G RAN testbed with realistic mobility traces, Agoran **improved eMBB slice throughput by 37% and URLLC latency by 73% while reducing PRB usage by 8.3% relative to a static baseline**【52†L69-L72】. It also demonstrates a light-weight fine-tuned LLM approach for decision-making. Limitations include complexity of the multi-agent design and reliance on accurate trust scoring. Relevance: Demonstrates practical multi-agent orchestration with concrete QoS outcomes (throughput, latency, resource use). It suggests that **stakeholder-centric negotiation** can flexibly meet slice SLAs. However, it assumes a **specific RAN environment** and does not explore generic MCP transport or scheduling policies.

- **“Enterprise-Grade Security for the Model Context Protocol (MCP)” (Narajala & Habler, 2025)**【19†L317-L323】 – This security-focused paper performs threat modeling for MCP deployments. Building on earlier work, it classifies vulnerabilities at each layer (Client, Server, Host, Data, Tools, Prompts). Key threats include **Tool Poisoning** (maliciously altered tool behavior), **Resource Exhaustion/DoS** (overuse of tools or session flooding), **Data Exfiltration** (leaking sensitive info via tools), and command-and-control channels between agents【19†L317-L323】. It proposes a suite of mitigation strategies (sandboxing, input validation, least-privilege, auditing, zero-trust networking, etc.), and discusses patterns for public and multi-server deployments. There are no performance evaluations; it’s purely analytical. Limitations: focuses on security rather than QoS, so does not propose scheduling or latency solutions. Relevance: Identifies potential **attack models and misbehavior** (e.g. malicious agents or compromised tools) that could undermine QoS (e.g. an agent flooding tools to degrade service). It underscores the need for **resource quotas and isolation** when many agents operate concurrently.

- **“From Language to Action: Task-Aware MCP Server Recommendation” (He *et al.*, 2026)**【22†L44-L52】【22†L58-L63】 – This paper addresses the challenge of automatically selecting MCP servers for given development tasks. They note fragmentation in the MCP ecosystem and mismatches between semantic relevance and tool compatibility. They introduce *Task2MCP*, a dataset mapping tasks to suitable servers (taxonomy-grounded). Using it, they build *T2MRec*, a recommendation model: a two-tower encoder for semantic retrieval, plus structural features (language compatibility, deployability, etc.), followed by LLM-based constrained re-ranking. In benchmarks on Task2MCP, T2MRec **“consistently improves ranking performance” (Recall, NDCG, etc.) over traditional and LLM-based baselines**【22†L58-L63】. The evaluation uses ranking metrics (Recall@K, Precision@K, F1, NDCG). This is focused on tool selection, not QoS or transport. Limitations: does not consider network conditions or multiple concurrent agents. Relevance: Shows that as MCP grows, intelligent *tool discovery* is needed. The metrics (recall/NDCG) and methodology (task-query dataset) are useful references, but the work does not address latency guarantees or scheduling.

- **“Model Context Protocols in Adaptive Transport Systems: A Survey” (Chhetri *et al.*, 2025)**【27†L98-L107】【28†L47-L52】 – This broad survey examines how MCP can unify diverse adaptive transport (networks, IoT, vehicles, etc.). It documents the **“fragmentation crisis”** in current transport networks (isolated protocols, siloed context) and argues that MCP’s persistent sessions and JSON-RPC enable richer context sharing across layers【27†L98-L107】. It proposes a taxonomy of adaptive mechanisms (transport protocols, context frameworks, MCP-enabled architectures) and derives insights: (1) existing protocols like TCP/CUBIC have hit adaptability limits; (2) MCP’s semantically rich messages allow cross-domain coordination; (3) AI-driven networking demands integration beyond legacy protocols. It notes that strict QoS enforcement (bounded latency) can *strain resources and conflict with fairness*【28†L47-L52】. The paper compiles common adaptive algorithms (fast TCP, RL-based CC) and metrics (throughput, latency, reliability, coordination rate)【28†L47-L52】【61†L1089-L1091】. It ends with a research roadmap for MCP in networks. This is conceptual; no new experiment. Limitations: very high-level and general. Relevance: Highlights issues directly pertinent to MCP-QoS, such as **trade-offs between latency guarantees and fairness**【28†L47-L52】, the need for multi-metric evaluation, and potential network transport (QUIC, HTTP/3, MQTT) for MCP. However, it does not prescribe specific scheduling or enforcement mechanisms.

- **“Model Context Protocol-based Internet of Experts for Wireless LLM Agents” (Liu & Du, 2025)**【32†L63-L67】【33†L128-L133】 – This paper proposes integrating LLMs with wireless expert modules via MCP. Domain-specific “experts” (e.g. LoS detector, Doppler analyzer) are hosted as MCP tools. The LLM queries these experts at inference without retraining its parameters, fusing their outputs into its reasoning. In experiments on wireless tasks, the **IoX framework (LLM + MCP experts) improves classification accuracy by ~40–50% over an LLM-only approach**【32†L63-L67】. They implement a proof-of-concept system: the LLM routes queries to expert classifiers (via MCP) and uses the results to ground its answers. Limitations: focused on wireless signal classification; does not address system-level performance or multi-agent load. Relevance: Demonstrates the *real-time composition* of LLM and tool services (through MCP) to enhance correctness. By offloading feature extraction to experts, it reduces hallucination in LLM outputs. For QoS, it shows that **latency can remain low** since only small tensors are exchanged【33†L99-L104】. It suggests future need to handle many LLMs querying many experts concurrently (multi-agent congestion).

- **“NetMCP: Network-Aware Model Context Protocol Platform for LLM Extension” (Li *et al.*, 2025)**【40†L39-L47】 – NetMCP addresses the lack of network-awareness in MCP server selection. They build a testbed with five heterogeneous network states (varying delay/loss) and a benchmark tool set. They then propose **SONAR**, a routing algorithm that jointly considers semantic relevance and current network QoS (latency, availability, load) when selecting an MCP server. In this controlled environment, SONAR **“consistently improves task success rate and reduces completion time and failure number”** compared to semantic-only or LLM baselines【40†L39-L47】. Key metrics include Task Success Rate, latency to completion, and failure count. Limitations: assumes a central broker model and static tasks; multi-user fairness is not studied. Relevance: Directly targets dynamic scheduling: it shows that **incorporating real-time network conditions** into tool routing is beneficial【40†L39-L47】. It provides a starting point for QoS-aware scheduling and a benchmark platform, but its focus is still single-agent (per-task) selection.

- **“Towards Agentic Test-Driven Quality Assurance for 6G Networks” (Tranoris *et al.*, 2026)**【50†L233-L242】【50†L383-L392】 – This work tackles SLA compliance in highly autonomous 6G orchestration. They propose an intent-based framework where agents iteratively refine a user’s high-level intent into a formal specification, then *automatically derive validation tests (SLA/SLO tests) from that intent* before provisioning【50†L233-L242】. This mirrors test-driven development: SLA tests are expected to initially fail and are “earned” as the network is configured. The system uses TM Forum information models to translate high-level offerings into service/resource/test specifications. They prototyped this by extending the OpenSlice orchestrator and integrating MCP calls for real-time knowledge. Preliminary evaluation (multiple open-source LLMs) shows **substantial variability in tool reliability and hallucinations**, highlighting the need for robust grounding of SLAs. No traditional networking experiments are provided; this is largely an architecture and initial feasibility demonstration. Relevance: Introduces the concept of *continuous SLA validation* and linking SLAs to measured telemetry【50†L383-L392】. It emphasizes deriving SLOs (latency, reliability, throughput, etc.) from business intent【50†L253-L261】 and integrating them into orchestration. It does not address network scheduling per se, but suggests the importance of closed-loop verification of QoS targets.

# Comparative Attributes

We extract and tabulate attributes from the above papers to compare their approaches. The table below summarizes **SLO/SLA definitions, QoS metrics, scheduling or policies, transport protocols, experimental setups, and threat models**. Check marks (✓) indicate explicit coverage; otherwise we note specifics or “–” if not addressed.

| Paper / Attribute                    | SLO / SLA Definitions                      | QoS Metrics & Targets               | Scheduling / Policy Mechanisms    | Transport Types (MCP)                 | Experimental Setup (Benchmarks, Scale)      | Security / Attack Models                  |
|--------------------------------------|--------------------------------------------|-------------------------------------|-----------------------------------|---------------------------------------|--------------------------------------------|-------------------------------------------|
| **MCP Survey (Singh et al.)**【54†L351-L359】【55†L43-L44】   | None explicitly (conceptual; notes need for low-latency) | – (mentions *latency* as key goal)   | – (descriptive architecture)       | **Stdio**, **HTTP/SSE** (stream)【54†L351-L359】 | None (conceptual survey)                  | General: access control, encryption, sanitization required【55†L43-L44】 (no specific threat model) |
| **AgentSLA (Louimi et al.)**【11†L180-L188】【14†L165-L174】   | Formal SLA DSL for agent tasks (e.g. “response time < 50 ms”)【14†L165-L174】 | Accuracy, Precision, Recall; *Latency* (P50/P95) & *Throughput* explicitly listed【11†L180-L188】; cost metrics | – (framework only)                  | – (application-layer focus; no transport specified) | None (no runtime eval)                     | – (does not address security)             |
| **Agoran (Chatzistefanidis et al.)**【52†L57-L64】【52†L69-L72】 | Implicit through negotiation (Pareto-optimal slice objectives) | **Throughput** (eMBB), **Latency** (URLLC), PRB usage【52†L69-L72】 | **Multi-agent negotiation**; rule-based trust scoring (Judicial branch)【52†L57-L64】 | – (RAN-level; MCP not explicitly detailed) | Private 5G RAN testbed; realistic mobility traces; multi-slice traffic【52†L69-L72】 | Trust model: detects malicious agents, penalizes via incentives【52†L57-L64】 |
| **MCP Security (Narajala & Habler)**【19†L317-L323】 | – (not QoS-focused) | – | – | – | – | **Threat categories:** Tool Poisoning; Resource Exhaustion/DoS; Data Exfiltration; C2 channels; Update hijack; Credential compromise【19†L317-L323】 |
| **Task→MCP Recommendation (He et al.)**【22†L44-L52】【22†L58-L63】 | – | Ranking metrics: Recall@k, Precision@k, F1, NDCG【22†L58-L63】 (for recommender performance) | – (focus on relevance scoring, LLM re-ranking) | – (application-layer dataset; MCP servers assume HTTP/JSON) | Task2MCP dataset (multi-domain dev tasks, thousands of tasks & servers)【22†L44-L52】 | – (does not consider security/adversarial behavior) |
| **Adaptive Transport Survey (Chhetri et al.)**【27†L98-L107】【28†L47-L52】 | SLA not directly defined, but acknowledges *latency*, *reliability*, *throughput*, *fairness* as requirements【50†L251-L259】 | **Throughput**, **Latency**, **Reliability**, packet loss; *coordination success rate*【61†L1089-L1091】; mentions *bounded-latency service classes* (best-effort→guaranteed)【28†L47-L52】 | Discusses TCP/QUIC CC (CUBIC, BBR), RL-based CC; notes *fair queuing and priority scheduling* implicitly (e.g. priority for latency-sensitive traffic)【28†L13-L22】【28†L47-L52】 | Mentions underlying protocols: TCP, UDP, **QUIC/HTTP3**【28†L85-L89】; also discusses *MCP’s use of HTTP/REST, WebSockets, MQTT*, etc【30†L25-L32】【28†L25-L33】 | Survey only; notes use of simulation (SUMO, NS3) and testbeds for prototyping; lists limitations of each method【61†L1085-L1093】 | Mentions network attacks (DDoS, intrusion)【61†L1153-L1161】; privacy (data leaks) |
| **MCP-based Internet of Experts (IoX)**【32†L63-L67】 | – | **Accuracy** (classification accuracy improvement of 40–50% vs. LLM-only)【32†L63-L67】 | – | – | Proof-of-concept experiments on wireless tasks (e.g. LoS detection); several LLM backends evaluated | – (focus on LLM hallucination issues, no explicit attack model) |
| **NetMCP (Li et al.)**【40†L39-L47】 | Not stated as SLA but targets *task success* and completion time guarantees | **Task Success Rate**, **Completion Time**, **Failure count**【40†L39-L47】 | **SONAR algorithm**: semantic relevance + network QoS (latency, availability) for routing | – (network-aware evaluation; MCP assumed over HTTP/JSON) | Custom platform: 5 network states (latency profiles), 4 topics, 6 budgets; synthetic workloads【40†L39-L47】 | – (network model includes failures/loss; not security adversaries) |
| **Agentic 6G QA (Tranoris et al.)**【50†L233-L242】【50†L383-L392】 | SLA/SLO definitions derived from user intent (via TM Forum models)【50†L233-L242】 | Mentions *latency, reliability, throughput, cost, sustainability* as volatile SLAs【50†L251-L259】; ties SLO tests to **telemetry and test results**【50†L383-L392】 | – (policy is intent orchestration and test derivation) | – | Prototype on OpenSlice with multi-agent message bus; LLM evaluation on intent-phase (TM Forum KB) | – (focus on robustness to LLM hallucination; no explicit attack model) |

# Identified Gaps and Open Problems

Across these works, **several gaps** emerge for MCP-QoS:

- **Multi-Agent Congestion and Fairness:** None of the surveyed papers studies **concurrent MCP usage by multiple agents** with competing workloads. For example, if dozens of LLM agents simultaneously call MCP tools, how to **allocate bandwidth and processing fairly**? Adaptive transport literature notes fairness challenges (e.g. TCP CUBIC struggles with fairness in heterogeneous flows【28†L19-L22】) and suggests priority queuing, but no MCP-specific mechanism is proposed. Security work suggests resource quotas【19†L317-L323】, but there’s no detailed policy (e.g. *token buckets*, *Weighted Fair Queuing (WFQ)*, *backpressure* for MCP requests). **Open problem:** designing MCP-level admission control and scheduling so that latency-sensitive queries (e.g. URLLC) meet guarantees while preventing denial of service by heavy users.

- **Latency and Tail Guarantees (P50/P95/P99):** Existing evaluations focus on means (completion time, average latency) or success rates. None measures *percentile latencies* (P95/P99) under load. As the Adaptive Transport survey notes, **strict latency bounds** often entail resource trade-offs【28†L47-L52】. To support SLAs (like p99 latency < X ms), MCP systems need enforcement and worst-case analysis. **Open problem:** how to monitor and enforce high-percentile latency bounds in an MCP network with variable tool durations and network delays. This may require real-time telemetry and dynamic reprioritization.

- **Adaptive Enforcement of QoS:** While NetMCP shows that routing can adapt to network state【40†L39-L47】, no work implements **runtime adaptation of MCP scheduling**. For instance, if tool or server load rises, can the system throttle or reschedule tasks? The QA 6G paper hints at continuous verification【50†L383-L392】, but not at runtime control. **Open problem:** creating a closed-loop where MCP servers observe congestion metrics and adjust dispatch (e.g. pushback, rate limiting, or alternative transports) to uphold SLAs.

- **Transport Adaptation:** Only the MCP survey mentions multi-transport support (Stdio vs HTTP)【54†L351-L359】, and the Adaptive Transport survey speculates on QUIC/HTTP3【28†L85-L89】. No experiment compares **HTTP/1.1 vs HTTP/2 vs WebSocket vs QUIC** for MCP communication. Different transports have trade-offs (latency, multiplexing). **Open problem:** evaluating how protocol choice and transport layer settings impact end-to-end latency and throughput of MCP calls, especially under high concurrency. For instance, WebSockets or HTTP/2 might reduce handshake overhead for back-to-back requests, while QUIC can improve connection resilience.

- **Dynamic Policy and SLO Translation:** AgentSLA and 6G QA suggest ways to define SLOs, but **translating those SLOs into network and server policies is unresolved**. For example, an SLO “95th percentile response < 200 ms” needs mapping to CPU/memory allocations, retry limits, etc. **Open problem:** automated techniques to translate high-level SLAs into per-call budgets or scheduling weights in MCP servers, possibly using reinforcement learning or control theory.

- **Fairness vs Efficiency Trade-offs:** The transport literature notes that enforcing strict QoS (e.g. fixed-rate reservations) can reduce overall utilization【28†L47-L52】. In MCP, we must balance *fair access* (no starving agents) with *efficient throughput*. **Open problem:** designing fairness criteria (max-min, proportional) for MCP environments and studying how they impact latency vs utilization.

- **Security–Performance Interplay:** Security models (Narajala) identify *resource exhaustion by malicious agents*【19†L317-L323】. But enforcement mechanisms (authentication, throttling) might degrade performance. **Open problem:** integrating security constraints (e.g. per-agent quotas, anomaly detection) into the QoS framework without undermining legitimate low-latency service.

# Novelty Analysis of Proposed Claims

We map the (hypothetical) novelty claims of the MCP-QoS project against existing literature:

- **Claim:** *“Define and enforce detailed SLAs (with P50/P95/P99 latency, throughput, error-rate) for MCP interactions.”*  
  **Overlap:** AgentSLA already defines an SLA model for AI services, including latency and throughput metrics【11†L180-L188】【14†L165-L174】. The 6G QA approach similarly formalizes SLA tests (e.g. latency, reliability) from intent【50†L233-L242】【50†L383-L392】.  
  **Novelty:** However, explicitly measuring and enforcing specific percentile-based latency guarantees in an MCP server context is **not covered**. Prior works lack runtime QoS enforcement. To validate this claim, one would need to implement SLO monitoring (e.g. track P95 latency) on MCP calls under load and demonstrate enforcement (e.g. request scheduling) achieving the targets.  

- **Claim:** *“Priority scheduling or weighted fair queuing among MCP requests to ensure fairness and meet per-agent deadlines.”*  
  **Overlap:** The adaptive transport survey discusses transport-layer fairness and priority (e.g. for latency-sensitive flows)【28†L47-L52】, but no MCP-specific policy is given. Security literature suggests resource quotas【19†L317-L323】 but not a scheduling algorithm.  
  **Novelty:** Designing and evaluating an **MCP-specific scheduling mechanism** (e.g. WFQ or hierarchical token buckets) is novel. Evidence needed: simulation of many agents with differentiated priorities, measurement of tail latencies and fairness indices under the new scheduler versus FIFO or naive approaches.

- **Claim:** *“Adaptive tool routing that incorporates network state (latency, bandwidth) to optimize QoS.”*  
  **Overlap:** NetMCP (Li et al.) implements exactly this via the SONAR algorithm【40†L39-L47】. It jointly considers semantic relevance and network QoS to route tasks.  
  **Novelty:** The concept itself is not novel; it has strong overlap. To extend it, one could claim innovation in how the algorithm trades off relevance vs. latency (e.g. new joint-optimization formulation) or applying it at scale. Validation requires experiments similar to NetMCP (varying network conditions, measuring success rate and latency).

- **Claim:** *“Multi-transport support (e.g. HTTP/2, WebSocket, QUIC) for MCP with dynamic switching to meet QoS.”*  
  **Overlap:** The MCP survey mentions Stdio and HTTP/SSE support【54†L351-L359】. The adaptive survey notes QUIC/HTTP3 for low-latency【28†L85-L89】. But none evaluates multiple transports experimentally.  
  **Novelty:** Implementing and comparing multiple MCP transport options, and dynamically switching (e.g. fallback to QUIC on congestion) would be novel. Validation: measure TCP vs HTTP/2 vs WS vs QUIC for MCP calls under load/packet loss, demonstrating which yields lower P95 latency or better throughput.

- **Claim:** *“Backpressure or flow control mechanisms integrated into MCP to prevent overload.”*  
  **Overlap:** No prior work explicitly uses backpressure in MCP. The Adaptive survey suggests centralized vs distributed control, but no specific backpressure protocol【28†L47-L52】.  
  **Novelty:** Implementing a custom backpressure (e.g. agents reduce request rate when seeing queue buildup) would be novel. Testing would involve creating artificial congestion (many requests, slow servers) and showing how backpressure stabilizes queue lengths or maintains latencies.

- **Claim:** *“Formal verification or continuous monitoring of SLA compliance using MCP’s context data.”*  
  **Overlap:** The 6G QA paper introduces test-driven SLA validation【50†L233-L242】. However, continuous runtime monitoring is not thoroughly addressed.  
  **Novelty:** If the claim involves real-time verification (beyond static tests) or proving correctness of SLA enforcement logic, that goes beyond existing frameworks. Validation could involve closed-loop control experiments: define SLA, let agents perform actions, and show that violations trigger automated corrective actions.

In summary, **claims around agentic QoS enforcement (scheduling, backpressure, percentile guarantees)** appear largely novel, as existing works either focus on semantics, selection, or static orchestration. Claims overlapping prior work (e.g. agent SLA definitions or network-aware routing) must be justified by substantial enhancements or new evidence. Validating each claim would require building or extending prototypes (e.g. modify a NetMCP-like testbed) and measuring relevant metrics.

# Proposed Research Agenda

We propose a 9–12 month plan with concrete experiments, datasets, and evaluation metrics:

1. **Design MCP-QoS Mechanisms:** Based on gaps above, develop one or more QoS enforcement schemes for MCP servers. For example:
   - A **scheduling policy** (e.g. weighted fair queuing or priority classes) for incoming MCP requests.
   - A **network-aware routing** extension (building on SONAR) that uses live delay/bandwidth telemetry to choose among MCP servers or switch transports.
   - A **backpressure protocol** where clients/agents throttle requests when server queues are high.
   - Define SLA parameters (e.g. P95 latency thresholds) and how they translate to policy (e.g. request weights).

2. **Implement Prototype Platform:** Extend an existing MCP framework (e.g. open-source MCP server/client libraries) to include:
   - Instrumentation to measure per-request latency (start/end timestamps).
   - A configurable scheduler queue (e.g. FIFO vs. WFQ) in the MCP server.
   - Mechanism to monitor network state (ping times, TCP stats) and feed it into selection decisions (as in SONAR).
   - (Optionally) Support for alternative transports (set up HTTP/2 or QUIC endpoints).

3. **Develop Benchmarks and Workloads:**  
   - Use **Task2MCP** or **MCPMark** (if available) for realistic tool invocation patterns. For example, a mix of API calls: some quick (calculator), some slow (database query, model inference).
   - Include synthetic load generators: multiple simulated agents sending concurrent requests (e.g. threads calling tools).
   - Variation in **request profiles**: e.g. 80% small quick requests, 20% heavy compute calls.

4. **Metrics and Baselines:**  
   - **Latency**: Measure P50, P95, P99 of request completion times per class (e.g. high-priority vs low).  
   - **Throughput**: overall requests served per second.  
   - **Error/Falloff**: count of dropped or timed-out requests.  
   - **Fairness**: Jain’s fairness index among agents or request streams.  
   - **Success rate**: fraction of requests meeting their SLA target.  
   Baselines: 
   - FIFO scheduling (no QoS).  
   - Semantic-only routing (from NetMCP or MCP Zero).  
   - (If relevant) existing agent negotiation schemes (Agoran does not focus on scheduling but could provide macro results).
  
5. **Evaluation Plan:**  
   - **Small-scale tests (month 3–4):** Single MCP server, single-client throughput under increasing load. Compare FIFO vs new scheduler. Plot tail latency vs offered load.  
   - **Multi-agent tests (month 5–6):** Simulate N agents (threads or processes) each sending requests to possibly multiple MCP servers. Test fairness: e.g., one agent claims high priority SLA, others normal. Evaluate fairness index and SLA compliance.  
   - **Network variation (month 7–8):** Introduce latency and loss (e.g. using `tc` on Linux) to mimic network states. Test the network-aware routing: measure whether tasks select lower-latency servers effectively.  
   - **Stress and Adaptation (month 9):** Inject burst traffic or malicious flooding to test backpressure/fairness. See if systems degrade gracefully or prioritize critical tasks.  
   - Use synthetic and real workloads (e.g. IoX-style wireless tasks, Agoran-style slice requests) to demonstrate generality.

6. **Datasets and Tools:**  
   - *Datasets*: Leverage **Task2MCP** for semantic tests【22†L44-L52】; generate synthetic workloads. Use any available MCP-relevant tool catalogs (e.g. Community MCP Hub).  
   - *Tools*: MCP client/server libraries (e.g. Anthropic’s MCP implementations), container orchestration (Docker) to simulate multiple nodes, network emulation (`tc`, Mininet).  
   - *Evaluation*: Use Prometheus/Grafana for metrics collection; or custom logging with Python or Go.

7. **Timeline (9–12 months):**  

```mermaid
gantt
    title MCP-QoS Research Timeline (9–12 months)
    dateFormat  YYYY-MM-DD
    section Setup and Preparation
    Literature Deep Dive         :done,    des1, 2025-06-15, 15d
    Platform & Env Setup         :crit,    des2, 2025-06-30, 2w
    section Implementation
    Extend MCP Scheduler         :crit,    des3, 2025-07-14, 4w
    Integrate Network Telemetry  :crit,    des4, 2025-08-11, 3w
    Implement Backpressure       :         des5, 2025-09-01, 3w
    section Experimentation
    Benchmark Design             :crit,    des6, 2025-09-22, 2w
    Small-Scale Testing          :         des7, 2025-10-06, 3w
    Multi-Agent Testing          :         des8, 2025-10-27, 3w
    Network Variation Testing    :         des9, 2025-11-17, 3w
    section Analysis & Writing
    Data Analysis                :         des10, 2025-12-08, 2w
    Paper Drafting               :crit,    des11, 2025-12-22, 3w
    Revisions & Submission       :crit,    des12, 2026-01-12, 2w
```

8. **Publication Outline:**  
   - *Introduction & Motivation:* Summarize MCP and need for QoS (citing [40], [52], [27]).  
   - *Related Work:* Cover AgentSLA, Agoran, NetMCP, IoX, adaptive networks【11†L180-L188】【40†L39-L47】. Highlight that none directly solve multi-agent scheduling.  
   - *Methodology:* Describe proposed MCP-QoS architecture (scheduler, network-aware router, etc.), formalize SLA models (inspired by AgentSLA [11] and 6G QA [50]).  
   - *Evaluation:* Show experimental setup, metrics (P99 latencies, fairness indices), and results (tables/plots). Compare to baselines (FIFO, semantic).  
   - *Expected Results:* We anticipate demonstrating that our policies significantly reduce tail latency and improve SLA compliance under heavy load, without unduly harming throughput or fairness.  
   - *Contributions:* Formal QoS mechanisms for MCP, open-source benchmark scripts, and empirical insights on trade-offs.

# Recommended Reading Order & Implementation Checklist

**Reading Order:** Start with high-level surveys and frameworks, then delve into specific techniques:
1. **MCP Fundamentals:** *Singh et al. survey*【54†L351-L359】 for MCP basics and [27†L98-L107] (Adaptive Survey) for context on transport fragmentation.  
2. **QoS/SLA Concepts:** *AgentSLA*【11†L180-L188】 for SLA modeling, and *Tranoris et al.*【50†L233-L242】 for SLA derivation from intent.  
3. **Existing MCP QoS Work:** *NetMCP (Li et al.)*【40†L39-L47】 to understand network-aware routing, and *Agoran*【52†L69-L72】 for multi-agent performance improvements.  
4. **Security & Robustness:** *Narajala & Habler*【19†L317-L323】 for threat models to anticipate.  
5. **Adaptive Networking:** *Chhetri et al.*【28†L47-L52】 for insights on fairness vs latency trade-offs in networked systems.  
6. **Application Case Studies:** *IoX (Liu & Du)*【32†L63-L67】 for tool integration, *He et al.*【22†L44-L52】 for benchmarking task recommendation.  

**Skills/Tools Checklist:**  
- **Programming:** Proficiency in Python or Go (for server/client implementation).  
- **Networking:** Familiarity with HTTP(S) protocol details, WebSockets/HTTP2, Linux `tc` for emulation.  
- **MCP Libraries:** Knowledge of existing MCP client/server SDKs (e.g. Anthropic’s MCP SDK).  
- **Databases:** Working with in-memory queues (e.g. Redis) if implementing custom scheduler, or message brokers (RabbitMQ) for agents.  
- **Monitoring:** Experience with metrics collection (Prometheus) and plotting (Grafana, matplotlib).  
- **Machine Learning:** Ability to integrate LLMs (e.g. using HuggingFace) if needed for computing semantic relevance in routing.  
- **Containerization:** Using Docker/Kubernetes to simulate distributed servers and network conditions.

By following this agenda—starting from foundational understanding, then prototyping scheduler and routing algorithms, and finally rigorous experimentation—we aim to produce a comprehensive publishable study on MCP-QoS.

**Sources:** Primary references above【54†L351-L359】【11†L180-L188】【52†L57-L64】【19†L317-L323】【22†L44-L52】【27†L98-L107】【28†L47-L52】【32†L63-L67】【40†L39-L47】【50†L233-L242】 (cite-annotated in text).
