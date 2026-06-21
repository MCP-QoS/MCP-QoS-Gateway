I went through the main papers you uploaded and then expanded outward to the closest related work I could find around MCP, agent SLAs, MCP security, MCP recommendation/routing, adaptive transport, 6G agentic orchestration, and adjacent LLM scheduling papers. I cannot honestly claim to have exhausted every paper on the entire web, but this is the deepest competitive landscape I can reconstruct from the material you gave me plus the most relevant adjacent work I found.

## 1) The MCP survey literature: what MCP is, and what it is not

The MCP survey paper is the foundational “what is MCP?” reference. It frames MCP as a client–server protocol for standardized tool/context exchange, with structured messaging, dynamic tool discovery, and a security-oriented design goal. Crucially, it also says the evidence base is still thin: the protocol is promising, but long-term performance data are limited, and the paper explicitly positions low-latency scalable interaction as an open problem rather than a solved one. That matters for your project because it gives you permission to claim that the field is still early and empirical performance work is missing. 

The survey also makes a useful conceptual distinction that your work can reuse: MCP is not just “a protocol for tools,” but an integration layer that standardizes prompts, tools, resources, and transport. In other words, MCP is already being treated as infrastructure. That is exactly why QoS, fairness, and service-level governance become natural next questions. The same survey is also careful to note that current MCP literature is mainly architectural and conceptual, not performance-engineering oriented. 

## 2) AgentSLA: the closest conceptual ancestor for your SLO language

AgentSLA is the cleanest prior work for the “define SLOs for agents” part of your proposal. It says agent-based software is moving from Model-as-a-Service to Agent-as-a-Service, and that QoS/SLA definition for agents remains an open challenge. Its main contribution is a quality model for AI agents, extended from ISO/IEC 25010, plus a DSL for writing SLAs. It explicitly treats latency and throughput as first-class concerns and gives examples such as response-time thresholds. 

What AgentSLA does **not** do is equally important. It does not provide runtime enforcement, queuing, scheduling, or congestion control; it is primarily a specification and validation language. So if you build MCP-QoS, your “formal SLO model” can cite AgentSLA as the conceptual foundation, but your novelty must come from taking those abstractions and turning them into a live enforcement system for MCP traffic under contention. 

## 3) MCP security papers: the field already knows MCP has a new attack surface

The security papers make it impossible to pretend MCP is only a performance topic. The enterprise security paper builds a MAESTRO-style threat model, covering layers from foundation models to agent ecosystem, and it enumerates threats like tool poisoning, denial of service, client interference, data leakage, server spoofing, and prompt-related manipulation. It then proposes defense-in-depth and Zero Trust controls. That is highly relevant because it shows MCP deployments are already being treated as operationally sensitive systems, not just developer conveniences. 

The benchmark literature goes even further. MCPSecBench claims a systematic taxonomy of MCP security, a modular benchmark spanning multiple MCP providers, and strong vulnerability rates across platforms. It is paired with related work such as MCPTox and MCP-SafetyBench, which respectively focus on tool poisoning and broader multi-turn safety evaluation on real MCP servers. The important takeaway for your project is that security has already become a well-defined research thread around MCP, but those papers are orthogonal to QoS: they benchmark attack surfaces, not tail latency, fairness, or service isolation. ([arXiv][1])

A newer security paper, “Securing the Model Context Protocol,” is especially relevant because it shows that tool poisoning can be framed as semantic attacks on tool metadata and that layered mitigations can reduce unsafe calls without model fine-tuning. That reinforces the idea that MCP research is moving from “what can we connect?” to “how do we govern the connection?”—but again, governance there is security governance, not performance governance. ([arXiv][2])

## 4) MCP ecosystem measurement and task-aware recommendation: the literature is rich on discovery, thin on performance governance

The task-aware recommendation paper is very important because it shows the MCP ecosystem has already become large and messy enough that discovery is a major problem. It introduces Task2MCP, a dataset of 4,800 development tasks and 5,642 MCP servers, and T2MRec, a model that jointly handles semantic relevance and structural feasibility. It also explicitly states that existing MCP work mostly measures the ecosystem or optimizes invocation, while systematic recommendation for real development tasks is still underexplored. 

That paper also gives you a useful “gap map.” It distinguishes MCP ecosystem analysis, tool retrieval, capability benchmarks, and task-specific recommendation. It names systems like MCP-Zero, MCP-RADAR, MCP-Bench, MCPMark, MCP-AgentBench, ScaleMCP, HGMF, JSPLIT, and MCP Bridge as improving discovery, retrieval, benchmarking, or infrastructure, but it also says these approaches mostly remain semantic-retrieval centered and do not fully integrate semantic relevance, structural feasibility, and supervised task–MCP alignment. That is a very important distinction for your novelty: these papers are about **which tool/server to pick**, not **how to maintain predictable service under many concurrent agents**. 

NetMCP sits near the same neighborhood but solves a different problem. It adds network awareness to MCP server routing, using a platform with five representative network states and a SONAR routing algorithm that jointly considers semantic similarity and network QoS. The result is better task success, lower completion time, and fewer failures compared with semantic-only baselines. In your literature review, NetMCP should be treated as the closest prior work on **MCP routing under operational conditions**, but it still routes **between servers** rather than enforcing QoS **within a shared server under multi-agent contention**. ([arXiv][3])

## 5) Adaptive transport and context-aware networking: useful as theory, not as direct prior art

The adaptive transport survey is not an MCP-QoS paper, but it is very useful for framing why MCP could evolve into an operational control layer. It argues that transport systems are fragmenting across protocols and contexts, and that MCP-like architectures can unify context exchange across heterogeneous systems. It explicitly says MCP’s client–server structure and JSON-RPC semantics enable semantic interoperability, and it highlights a trade-off that matters for you: strict QoS can conflict with fairness and resource utilization. 

This survey is useful because it justifies your intuition that MCP is becoming infrastructure, not just an app-layer convenience. But it does not give you MCP-specific control mechanisms, queueing policies, or SLO enforcement. It is a conceptual bridge from networked systems to MCP, not a direct competitor. 

## 6) IoX: the clearest example that MCP is becoming a multi-expert runtime

The IoX paper is a nice proof that MCP is already being used as a runtime coordination mechanism for multiple expert models. It proposes an MCP-based Internet of Experts where an LLM queries wireless expert models for things like line-of-sight, Doppler, or fading, and it reports 40–50% accuracy gains over LLM-only baselines. Its real contribution is showing that MCP can connect an LLM to a pool of specialized tools at inference time without retraining the LLM. 

Why does this matter for your work? Because it expands the practical meaning of MCP from “tool calling” to “multi-expert execution fabric.” Once an LLM is querying multiple experts and multiple agents are sharing those experts, the system starts to look like a shared service platform with contention, not a simple API glue layer. IoX therefore strengthens the motivation for QoS, but it does not study QoS itself. 

## 7) Agoran and the 6G orchestration papers: governance, negotiation, and assurance are becoming central themes

Agoran is one of the most interesting adjacent papers because it is not MCP-centric, but it does show how agentic systems are being used to govern real infrastructure. Agoran proposes a tripartite Legislative/Executive/Judicial marketplace for 6G RAN automation, where agents negotiate resource allocations and enforce trust, and it reports concrete gains on a 5G testbed: improved eMBB throughput, reduced URLLC latency, and lower PRB usage. The paper’s significance for you is conceptual: it demonstrates that agentic systems are now being used for **governance** and **resource brokerage**, not just prediction. 

The 6G test-driven QA paper pushes a related but distinct idea: move from post-deployment verification to test-driven quality assurance. It proposes intent co-creation, then automatic derivation of validation tests from that intent before provisioning. It also integrates MCP-enabled tool access for real-time knowledge retrieval. This is close to your SLO story because it treats validation as a first-class artifact and aligns objectives with tests; however, it still lives in network orchestration, not MCP server contention. 

The important synthesis here is that 6G papers are showing the broader pattern your work fits into: autonomous systems are beginning to require explicit governance, quality contracts, and runtime verification. MCP-QoS is the MCP-side analogue of that trend.

## 8) Scheduling and fairness papers in adjacent LLM systems: the mechanisms are established, but the layer is different

There is now a strong adjacent literature on fairness-aware and SLO-aware LLM scheduling, and this is exactly why your paper should not claim novelty for token buckets, WFQ, or adaptive throttling as mechanisms. FairBatching shows that fairness-aware batch formation can reduce TTFT tail latency while maintaining throughput and SLOs, and Justitia shows fair and efficient scheduling for LLM applications using virtual-time fair queuing. Both papers operate in the inference/GPU-serving layer, not MCP tool calls, but they demonstrate that fairness, burst handling, and tail-latency control are already established scheduling concerns. ([arXiv][4])

SLO-Aware Scheduling for LLM Inferences is even more directly relevant conceptually: it treats each request as having distinct SLOs and schedules accordingly, improving SLO attainment and reducing average latency. Scheduling the Unschedulable takes a client-side, black-box view and decomposes control into allocation, ordering, and overload control, showing that SLO-aware fairness can be pushed up the stack even when internals are hidden. Tail-Optimized Caching is another tail-latency paper that reinforces the broader lesson: the field increasingly evaluates system quality through tail behavior, not mean latency, and mechanisms are judged by their effect on SLO violations. ([arXiv][5])

These papers matter because they show that the *methodology* you want for MCP-QoS is credible and contemporary: define a service objective, design a scheduler/control mechanism, evaluate tail latency and compliance under realistic traces. What they do **not** show is how to do this for MCP sessions, tool calls, and shared MCP servers under multi-agent concurrency. That is your opening. ([arXiv][4])

## 9) What the literature collectively says about your project

When you line all of this up, a clean picture emerges. MCP survey work tells us the protocol is standardized but still early, with performance left underexplored. AgentSLA tells us agent QoS can and should be formalized. MCP security papers tell us MCP is already dangerous enough to require systematic governance. Task-aware recommendation and NetMCP tell us that discovery and server selection are already important, but they are different from performance isolation. IoX and Agoran show that MCP and agentic systems are moving into multi-expert, multi-stakeholder, real-time settings. The LLM scheduling literature shows that fairness and tail latency are active research problems in adjacent serving layers.

The gap left open by all of them is very specific: there is still no MCP-focused paper that characterizes latency degradation under concurrent multi-agent load, defines formal service-level objectives for MCP tool providers, and enforces those objectives with a transparent control layer that can sit in front of existing MCP servers. That statement is much stronger and safer than saying “there is zero competition,” because it is positively grounded in what the literature actually covers.

## 10) What this means for novelty in MCP-QoS

After this review, I would rank your novelty like this: strongest are the MCP degradation curves, the latency decomposition, and the formal MCP SLO model; strong are the session-context-aware tier classification and fairness guarantees; moderate is the proxy itself; and weakest, as standalone claims, are token buckets, WFQ, and adaptive throttling, because those mechanisms are already well established in adjacent scheduling and QoS literature. The paper should therefore present those mechanisms as the implementation substrate for the real novelty: MCP-specific measurement, formalization, and enforcement. ([arXiv][4])

If you want, I can turn this into a publication-style “Related Work” section next, with subheadings and prose you can paste directly into the paper.

[1]: https://arxiv.org/abs/2508.13220?utm_source=chatgpt.com "MCPSecBench: A Systematic Security Benchmark and Playground for Testing Model Context Protocols"
[2]: https://arxiv.org/abs/2512.06556?utm_source=chatgpt.com "Securing the Model Context Protocol: Defending LLMs Against Tool Poisoning and Adversarial Attacks"
[3]: https://arxiv.org/abs/2510.13467?utm_source=chatgpt.com "NetMCP: Network-Aware Model Context Protocol Platform for LLM Capability Extension"
[4]: https://arxiv.org/abs/2510.14392?utm_source=chatgpt.com "FairBatching: Fairness-Aware Batch Formation for LLM Inference"
[5]: https://arxiv.org/abs/2504.14966?utm_source=chatgpt.com "SLO-Aware Scheduling for Large Language Model Inferences"
