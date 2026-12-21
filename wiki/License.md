# MCP-QoS: License & Citation

## Introduction
The MCP-QoS software framework is licensed under the permissive open-source MIT License. When referencing this work, the project papers, or the software runtime in academic publications, research articles, or technical reports, please use the provided BibTeX or Citation File Format (CFF) citations.

---

## Purpose
Establishing a clear open-source licensing agreement guarantees that researchers and developers can freely copy, modify, distribute, and embed the framework proxy within their systems. Providing standard citation blocks ensures that academic attributions are compiled correctly across indexers, maintaining consistency in systems literature.

---

## Explanation

### 1. Software License
The MCP-QoS codebase is licensed under the **MIT License**:

```
MIT License

Copyright (c) 2026 The MCP-QoS Authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

### 2. Academic Citation

#### BibTeX Format
If you use MCP-QoS in your research or reference its queueing models, please cite it using:

```bibtex
@software{mcpqos2026,
  title  = {MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework 
            for Model Context Protocol Tool Serving},
  author = {Sudharsanselvaraj},
  year   = {2026},
  url    = {https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures}
}
```

#### Citation File Format (CFF) Reference
For CFF-compatible package indexers:
```yaml
cff-version: 1.2.0
message: "If you use MCP-QoS in your research, please cite it as below."
title: "MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework for Model Context Protocol Tool Serving"
abstract: >-
  MCP-QoS is a cross-layer quality-of-service system for the Model Context Protocol (MCP)
  tool-serving layer. It inserts a payload-semantic proxy (classify, weighted-fair-queue,
  per-backend admission) and a QoS Placement Controller that identifies each shared backend's
  effective concurrency online by active probing, then re-places enforcement to protect a
  latency-critical interactive tier under multi-agent load — with no prior knowledge of backend
  capacity.
type: software
authors:
  - family-names: "Sudharsanselvaraj"
    given-names: ""
repository-code: "https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures"
url: "https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures"
license: MIT
version: "0.0.1"
date-released: "2026-07-11"
```

---

## Examples

### Reference Citation in LaTeX
To cite the system inside a LaTeX paper:
```latex
The multi-agent tool serving infrastructure was managed using the 
MCP-QoS runtime framework \cite{mcpqos2026}.
```

---

## Notes
> [!NOTE]
> The citation parameters are updated dynamically in the repository root file `CITATION.cff` to track release tag versions and publishing dates.

---

## Related Pages
* [Home](Home.md) — Documentation index.
* [Research Paper](Research-Paper.md) — Thesis parameters.
* [Research Handbook](Research-Handbook.md) — Handbook volumes.

---

## Navigation Footer
[<- Previous Page: API Reference](API-Reference.md) | [Home](Home.md)
