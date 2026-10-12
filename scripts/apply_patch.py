import os

paper_dir = "/Users/sudharsan/Downloads/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures-main/paper/tex"
main_path = os.path.join(paper_dir, "main.tex")
out_path = os.path.join(paper_dir, "main_sb.tex")
refs_path = os.path.join(paper_dir, "refs.bib")

with open(main_path, "r", encoding="utf-8") as f:
    text = f.read()

# 1. Preamble macro
text = text.replace(
    r"\newcommand{\tier}[1]{\textsf{#1}}",
    r"""\newcommand{\tier}[1]{\textsf{#1}}
\newcommand{\todo}[1]{\textcolor{red}{[\textbf{TODO:} #1]}}"""
)

# 2. Abstract
abstract_addition = r"""Finally, we examine a property of the agents themselves that classical congestion control assumes away.
In a pre-registered pilot (one 8B-parameter model, 20 agents), a roughly $13\times$ rise in real tool
latency left every agent's choices unchanged, whereas a one-line textual ``busy'' notice shifted them
sharply, largely by deferring rather than diverting. We model this response, derive a delay-stability
condition for text-based backpressure, and describe a randomized hint mechanism whose wait estimates are
driven by the controller's identified capacity. This last part is preliminary: it rests on one model at small
scale, and we scope it accordingly.
\end{abstract}"""

text = text.replace(r"\end{abstract}", abstract_addition)

# 3. Intro contribution list
contrib_target = r"""  adaptive concurrency limiter, and we show---through this comparison and an ablation against
  an opaque payload-agnostic limiter---that online identification, not the enforcement
  mechanism, is the distinguishing capability (\cref{sec:eval})."""

contrib_replacement = r"""  adaptive concurrency limiter, and we show---through this comparison and an ablation against
  an opaque payload-agnostic limiter---that online identification, not the enforcement
  mechanism, is the distinguishing capability (\cref{sec:eval}).
  \item We report a pre-registered pilot indicating that LLM agents do not react to real tool
  latency but do react to textual congestion notices, formalize the resulting agent-in-the-loop
  dynamics, and show how \sys{}'s identified capacity can drive calibrated, randomized in-band
  hints (\cref{sec:agentreact,sec:agentmodel,sec:semhint,sec:rq9}). This contribution is preliminary
  (one model, small scale) and is scoped as such."""

assert contrib_target in text, "Contrib target not found"
text = text.replace(contrib_target, contrib_replacement)

# 4. Motivation Section 2
sec2_target = r"""  \label{fig:whyfail}
\end{figure}

\subsection{Problem statement}"""

sec2_replacement = r"""  \label{fig:whyfail}
\end{figure}

\subsection{Do agents react to congestion?}
\label{sec:agentreact}
Classical congestion control rests on an assumption about the endpoint: a sender slows when it observes
delay or loss. Controllers that move the admission limit at the proxy, as ours does, do not depend on
the endpoint reacting. Any scheme that relies on \emph{agents} to shed or redirect load does. We therefore
ran a pre-registered pilot (Stage A; design frozen in the artifact, decision rules fixed before data) asking what
an agent responds to. Each agent answers lookup questions through two substitutable tools:
a congested, authoritative \texttt{primary} backed by a bounded PostgreSQL pool, and a less congested but stale
\texttt{replica}. Four cells vary what the agent can learn about the congestion: no signal (A1), placebo text (A2),
a scripted textual notice that the tool is busy with an expected latency (A3), and real backend congestion with
no notice (A4). Real latency and contention are genuine; answers are synthetic. The model is a single
locally served \texttt{qwen3:8b} (Q4\_K\_M), with 20 agents and 200 decisions per cell.

\begin{table}[t]
  \centering\small
  \caption{Stage A pilot (pre-registered). Contrasts are differences in the share of decisions choosing
  the signaled tool, with paired cluster-bootstrap 95\% intervals over agents.}
  \label{tab:stagea}
  \begin{tabular}{lrl}
    \toprule
    Contrast & Estimate & 95\% CI \\
    \midrule
    A3 $-$ A2: textual busy notice (primary) & $-64.5$ pp & $[-84.5,\,-44.5]$ \\
    A4 $-$ A1: real congestion, no notice & $0.0$ pp & $[0.0,\,0.0]$ \\
    A2 $-$ A1: placebo text & $+10.5$ pp & $[0.0,\,+25.5]$ \\
    A3 $-$ A2, waits excluded (sensitivity) & $-35.4$ pp & $[-62.6,\,-9.1]$ \\
    \bottomrule
  \end{tabular}
\end{table}

\Cref{tab:stagea} shows two things. First, real congestion had no effect: median wall time on the signaled tool
rose from \SI{114}{\milli\second} (A1) to \SI{1511}{\milli\second} (A4), roughly $13\times$, yet the
action sequences were identical in A1 and A4 for all 20 agents, even though each observation reports the elapsed time.
Second, a one-line textual notice cut use of the signaled tool by 64.5 pp. The response is not a clean diversion:
when the congested primary was flagged, agents waited on 84\% of decisions and switched on 16\%, whereas when the
replica was flagged all agents switched. The response therefore depends on \emph{which} tool is flagged, a point
\cref{sec:agentmodel} builds in. We read the pilot as evidence that, for this model, text is the effective
congestion channel and latency is not; \cref{sec:limits} states why we do not read it more strongly.
The agent prompt instructs that ``the user is waiting and wants accurate answers'' but does not define an explicit latency deadline or penalty; thus A4 reflects agent choice when latency is directly observed in tool feedback but not explicitly penalized.

\subsection{Problem statement}"""

assert sec2_target in text, "Sec2 target not found"
text = text.replace(sec2_target, sec2_replacement)

# 5. Formulation Section 3
sec3_target = r"""penalties beyond the linear value---natural extensions on the SLA-management side that sit
above our enforcement layer.

\subsection{Assumptions and threat model}"""

sec3_replacement = r"""penalties beyond the linear value---natural extensions on the SLA-management side that sit
above our enforcement layer.

\subsection{Agents in the loop: response and stability}
\label{sec:agentmodel}
\paragraph{Response.} A hint reports a wait estimate $\hat w$ for a saturated backend. An agent that receives it
defers with probability $f_d(\hat w)$, diverts to an alternative with probability $f_v(\hat w)$, and otherwise proceeds.
These functions depend on the flagged tool's role (authoritative or substitute); \cref{sec:agentreact} measures one point
of each, not a curve.

\paragraph{Effect on the knee.} Deferral lengthens an agent's effective think time to
$Z_{\mathrm{eff}} = Z + f_d\,\hat w$, which moves the knee of \cref{sec:qmodel} to
$N^{*} = c\,(1 + Z_{\mathrm{eff}}/S)$. Because $\hat w$ itself depends on the population, this is a fixed-point equation, not a
closed form; we evaluate it numerically in the twin.

\paragraph{Loop stability.} Let $x(t)$ be the fraction of agents actively issuing calls, $g(x)$ the wait signal the proxy
reports when a fraction $x$ is active (taken quasi-static and increasing), $f(\cdot)$ the deferral probability, and $\Delta$ the
total feedback delay (signal computation plus the agent's reasoning turn). If each agent revises its behavior at rate $\kappa$,
\begin{equation}
  \dot x(t) = \kappa\bigl[\,1 - f\bigl(g(x(t-\Delta))\bigr) - x(t)\,\bigr].
  \label{eq:fluid}
\end{equation}
Let $x^{*}$ be an equilibrium and define the loop gain $\varphi = f'(g(x^{*}))\,g'(x^{*}) \ge 0$.

\begin{proposition}[Delay stability of text backpressure]
\label{prop:delay}
Linearizing \cref{eq:fluid} about $x^{*}$ gives $\dot y(t) = -\kappa\,y(t) - \kappa\varphi\,y(t-\Delta)$. (i) If
$\varphi \le 1$, the equilibrium is locally asymptotically stable for every $\Delta \ge 0$. (ii) If $\varphi > 1$, it is
locally asymptotically stable if and only if
\begin{equation}
  \Delta < \Delta_{\mathrm{crit}} = \frac{\arccos(-1/\varphi)}{\kappa\sqrt{\varphi^{2}-1}}.
  \label{eq:dcrit}
\end{equation}
\end{proposition}
\begin{proof}[Sketch]
The characteristic equation is $\lambda + \kappa + \kappa\varphi e^{-\lambda\Delta} = 0$. For $\varphi \le 1$ no root reaches
the imaginary axis (the classical delay-independent condition for $\dot y = -a y - b y(t-\Delta)$ with $a \ge b > 0$). For
$\varphi > 1$ a root crosses at $\lambda = i\omega$ with $\omega = \kappa\sqrt{\varphi^{2}-1}$ and $\cos\omega\Delta = -1/\varphi$,
which gives \cref{eq:dcrit}; the crossing is from left to right as $\Delta$ increases. We also checked the threshold by direct
numerical integration of the linear equation, which was stable below $\Delta_{\mathrm{crit}}$ and divergent above it.
\end{proof}

\begin{remark}
A hard threshold response (every agent defers once $\hat w$ exceeds a limit) has unbounded slope, so $\varphi \to \infty$ and
$\Delta_{\mathrm{crit}} \to 0$: synchronized on/off herding at any delay. A randomized ramp,
$f(\hat w) = \mathrm{clip}\bigl((\hat w - w_0)/(w_1 - w_0),0,1\bigr)$, bounds the slope by $1/(w_1-w_0)$ and so bounds
$\varphi$. This is the marking-probability idea of RED and ECN~\cite{floyd1993red} and the fluid-model stability analysis
of delayed congestion feedback~\cite{hollot2001red,low2002congestion}; what is specific here is the receiver, an LLM agent whose
response curve $f$ must be measured. The proposition is local and stylized: it ignores heterogeneity among agents and treats $g$ as
quasi-static. Because the pilot measures only a single point of $f$, we cannot yet place a real deployment relative to
$\Delta_{\mathrm{crit}}$. \todo{estimate $f$ from a dose--response sweep over the stated wait, per flagged-tool role, and report $\varphi$ and $\Delta_{\mathrm{crit}}$ with intervals}
\end{remark}

\subsection{Assumptions and threat model}"""

assert sec3_target in text, "Sec3 target not found"
text = text.replace(sec3_target, sec3_replacement)

# 6. Design Section 4
sec4_target = r"""intervals with $>30\%$ throughput deviation) triggers re-identification only for persistent
changes, not transient noise.

% =====================================================================
\section{Implementation}"""

sec4_replacement = r"""intervals with $>30\%$ throughput deviation) triggers re-identification only for persistent
changes, not transient noise.

\subsection{Calibrated semantic hints}
\label{sec:semhint}
The pilot suggests that, for the model tested, the useful channel to an agent is text. \sys{} therefore adds an optional
hint path that reuses what the controller already identifies. When backend $b$ is saturated at its identified capacity $\hat c_b$,
the proxy estimates the wait a new call would face as
\begin{equation}
  \hat w_b = \frac{Q_b\,\hat S_b}{\hat c_b},
  \label{eq:wait}
\end{equation}
with $Q_b$ the proxy queue length and $\hat S_b$ the estimator's service-time average. We use the average, not the floor $S_{\min}$,
because the floor would understate the wait under load. A hint is attached to a response with probability
$q = \mathrm{clip}\bigl((\hat w_b - w_0)/(w_1 - w_0), 0, 1\bigr)$, drawn independently per call so that no shared state
synchronizes agents. The hint carries the wait estimate and, where the operator has declared an acceptable substitute, an
alternative tool. It is rendered as proxy-authored text in the result content, which is what the model reads, and optionally as a
structured field under a vendor-specific key (e.g., \texttt{\_meta["org.mcpqos/hint"]}).

Two points keep this honest. First, \cref{eq:wait} is only as accurate as $\hat c_b$. Blind identification settled within a
factor of roughly $1.25$ to $1.33$ of the true capacity in our runs (\cref{sec:rq7}), so hints inherit that error. Second,
capacity identification is not the only way to calibrate a wait: dividing queue length by the measured departure rate (Little's law)
needs no capacity estimate. Whether the identified capacity buys anything over that simpler estimator is an empirical question we
list as an ablation in \cref{sec:rq9}, not an assumption. Hints are also an injection surface: text a malicious upstream server writes into
a tool result could imitate a hint. The proxy strips its own reserved field from upstream responses, but we do not claim to detect
free-text spoofing; \cref{sec:limits} lists it as open.

% =====================================================================
\section{Implementation}"""

assert sec4_target in text, "Sec4 target not found"
text = text.replace(sec4_target, sec4_replacement)

# 7. Evaluation Section 6
eval_intro_target = r"""\subsection{Experimental questions}
Our evaluation is organized around eight questions. RQ1: is the latency cliff real and
severe? RQ2: does the queueing model of \cref{sec:qmodel} predict it? RQ3: does
payload-semantic scheduling and admission protect the interactive tier? RQ4: does the
controller match or beat a well-chosen static configuration---and a reactive adaptive
concurrency limiter---across operating points?
RQ5: does the approach scale? RQ6: does it hold the objective when a backend's capacity
changes at runtime? RQ7: does it work in front of unmodified, off-the-shelf MCP servers,
including identifying an undisclosed capacity? RQ8: which mechanisms are responsible for
the result? We additionally stress the \emph{bursty} load the introduction motivates
(\cref{sec:burst})."""

eval_intro_replacement = r"""\subsection{Experimental questions}
Our evaluation is organized around nine questions. RQ1: is the latency cliff real and
severe? RQ2: does the queueing model of \cref{sec:qmodel} predict it? RQ3: does
payload-semantic scheduling and admission protect the interactive tier? RQ4: does the
controller match or beat a well-chosen static configuration---and a reactive adaptive
concurrency limiter---across operating points?
RQ5: does the approach scale? RQ6: does it hold the objective when a backend's capacity
changes at runtime? RQ7: does it work in front of unmodified, off-the-shelf MCP servers,
including identifying an undisclosed capacity? RQ8: which mechanisms are responsible for
the result? RQ9: do agents react to congestion, and to which signal (\cref{sec:rq9})? We additionally stress the \emph{bursty} load the introduction motivates
(\cref{sec:burst})."""

assert eval_intro_target in text, "Eval intro target not found"
text = text.replace(eval_intro_target, eval_intro_replacement)

# 8. Add labels to RQ7 and RQ8
text = text.replace(
    r"\subsection{RQ7: unmodified servers and blind capacity identification (E11, E12)}",
    r"""\subsection{RQ7: unmodified servers and blind capacity identification (E11, E12)}
\label{sec:rq7}"""
)

text = text.replace(
    r"\subsection{RQ8: which mechanisms matter, and comparison to an opaque limiter (E13)}",
    r"""\subsection{RQ8: which mechanisms matter, and comparison to an opaque limiter (E13)}
\label{sec:rq8}"""
)

# 9. Add RQ9 after RQ8 / Figure ablation
rq8_end_target = r"""  \label{fig:ablation}
\end{figure}

\subsection{Sensitivity of the identification threshold}"""

rq8_end_replacement = r"""  \label{fig:ablation}
\end{figure}

\subsection{RQ9: do agents react to congestion, and to which signal?}
\label{sec:rq9}
\paragraph{Result so far (Stage A).} \Cref{tab:stagea} in \cref{sec:agentreact} is the evidence available today. For one 8B model with 20 agents,
a textual notice moved behavior and real latency did not, and the response was mostly deferral.
\paragraph{Planned evaluation (Stage B and extensions).} The pre-registered closed-loop stage compares no signal (B1), a broadcast
notice (B2), and randomized hints (B3) over repeated rounds, and decides two questions in advance: whether a shared signal synchronizes
agents (an index $H$ above its independent-choice value), and whether the signal improves infrastructure behavior without an unacceptable loss
of task utility, with utility defined as correct answers delivered within the deadline per agent-minute so that waiting counts against the signal.
\todo{implement Stage B in the artifact and report GO-2 and GO-3 with intervals; none of these results exist yet}
\todo{repeat Stage A with several additional models, including current frontier models, to test whether the pattern is model-specific}
\todo{dose--response sweep over stated wait and wording to estimate $f$ (feeds \cref{prop:delay})}
\todo{ablation: hint calibrated by identified capacity (\cref{eq:wait}) versus Little's-law wait from measured throughput versus an uncalibrated constant}
\todo{signal-integrity test: fraction of agents steered by a forged ``busy'' notice injected through a tool result}

\subsection{Sensitivity of the identification threshold}"""

assert rq8_end_target in text, "RQ8 end target not found"
text = text.replace(rq8_end_target, rq8_end_replacement)

# 10. Related work addition
related_target = r"""whose admission cap is \emph{identified online} from telemetry, validated against unmodified
off-the-shelf MCP servers and a calibrated twin.

% =====================================================================
\section{Limitations and Threats to Validity}"""

related_replacement = r"""whose admission cap is \emph{identified online} from telemetry, validated against unmodified
off-the-shelf MCP servers and a calibrated twin.

\paragraph{Agent-side adaptation to load.} HiveMind and CONCUR adjust limits at the proxy or scheduler using latency or cache signals
with AIMD-style rules~\cite{hivemind2026,concur2026}; they do not need the agent to react, so they are not contradicted by a latency-insensitive
agent. INFRAMIND conditions an agent's planner on live system load at the inference layer, training the planner jointly with a scheduler by
reinforcement learning~\cite{inframind2026}. PeakBench reports that agents dispatch parallel tool calls without regard to resource limits~\cite{peakbench2026}.
We study a different point: zero-training textual signals sent to off-the-shelf agents at the tool layer, and the stability of that loop.

% =====================================================================
\section{Limitations and Threats to Validity}"""

assert related_target in text, "Related target not found"
text = text.replace(related_target, related_replacement)

# 11. Limitations addition
limits_target = r"""tier manipulation (a client forging \texttt{X-Agent-Tier: interactive} to gain priority)
is outside the present scope and requires an authenticated control point.

We are therefore deliberate about what the results do and do not show."""

limits_replacement = r"""tier manipulation (a client forging \texttt{X-Agent-Tier: interactive} to gain priority)
is outside the present scope and requires an authenticated control point.

Eleventh, the agent-response results are a pilot: one 8B model, 20 agents, and 200 decisions per cell,
with a single stated wait level. The reading that agents are insensitive to latency is confounded with a rational
preference for the authoritative tool, because baseline use of that tool is already near ceiling; the pilot does not separate
the two. The stability condition of \cref{prop:delay} is local and stylized and needs a measured response curve before it says anything about
a real deployment. The hint's wait estimate inherits the capacity-identification error of the ninth limitation, and we have not yet shown it beats a
Little's-law estimate. Finally, free-text spoofing of hints through tool results is not addressed.

We are therefore deliberate about what the results do and do not show."""

assert limits_target in text, "Limits target not found"
text = text.replace(limits_target, limits_replacement)

with open(out_path, "w", encoding="utf-8") as f:
    f.write(text)

print("Successfully written", out_path)

# Update refs.bib with the new & missing citations
bib_entries = r"""
% ====== Added for the agent-response / semantic-backpressure extension ======
@article{floyd1993red,
  author  = {Floyd, Sally and Jacobson, Van},
  title   = {Random Early Detection Gateways for Congestion Avoidance},
  journal = {IEEE/ACM Transactions on Networking},
  volume  = {1},
  number  = {4},
  pages   = {397--413},
  year    = {1993}
}

@inproceedings{hollot2001red,
  author    = {Hollot, Christopher V. and Misra, Vishal and Towsley, Don and Gong, Wei-Bo},
  title     = {A Control Theoretic Analysis of {RED}},
  booktitle = {Proc.\ IEEE INFOCOM},
  year      = {2001}
}

@article{low2002congestion,
  author  = {Low, Steven H. and Paganini, Fernando and Doyle, John C.},
  title   = {Internet Congestion Control},
  journal = {IEEE Control Systems Magazine},
  volume  = {22},
  number  = {1},
  pages   = {28--43},
  year    = {2002}
}

@article{inframind2026,
  author  = {Kabir, Ahasan and Xue, Jiaqi and Zheng, Mengxin and Lou, Qian},
  title   = {{INFRAMIND}: Infrastructure-Aware Multi-Agent Orchestration},
  journal = {arXiv preprint arXiv:2606.11440},
  year    = {2026}
}

@article{peakbench2026,
  author  = {Chen, Zhi-Kai and Zhong, Xu-Xiang and Li, Song-Yan and Zhan, De-Chuan and Ye, Han-Jia},
  title   = {{PeakBench}: Benchmarking Resource-Aware Tool Invocation in {LLM} Agents},
  journal = {arXiv preprint arXiv:2608.24509},
  year    = {2026}
}

@article{scorpio2025neurips,
  author  = {Tang, Yinghao and Lan, Tingfeng and Huang, Xiuqi and Lu, Hui and Chen, Wei},
  title   = {{SCORPIO}: Serving the Right Requests at the Right Time for Heterogeneous {SLO}s in {LLM} Inference},
  journal = {arXiv preprint arXiv:2505.23022},
  year    = {2025}
}

@article{niyama2026adaptive,
  author  = {Sheng, Ying and Zheng, Lianmin and Hao, Yuan and Zhang, Hao and Stoica, Ion},
  title   = {Adaptive {SLO}-Aware Scheduling for Multi-Tenant Large Language Model Serving},
  journal = {arXiv preprint arXiv:2504.14966},
  year    = {2026}
}

@article{agentix2026nsdi,
  author  = {She, Jianshu and others},
  title   = {Resource Allocation and Scheduling for Interactive Agent Inference Workloads},
  journal = {arXiv preprint arXiv:2601.22705},
  year    = {2026}
}
"""

with open(refs_path, "r", encoding="utf-8") as f:
    refs_text = f.read()

if "floyd1993red" not in refs_text:
    with open(refs_path, "a", encoding="utf-8") as f:
        f.write("\n" + bib_entries.strip() + "\n")
    print("Updated", refs_path)
else:
    print("refs.bib already contains new entries")
