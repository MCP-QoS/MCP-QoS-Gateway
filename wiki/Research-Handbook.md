# MCP-QoS: Research Handbook

## Introduction
The **MCP-QoS Research Handbook** is a comprehensive, 14-chapter companion manual designed to preserve the engineering rationale, design decisions, and conceptual background behind the project. Ranging over four distinct volumes, the handbook spans approximately 70 pages of theoretical context and implementation mappings.

---

## Purpose
While academic papers are strictly bounded by page limits (typically 12 pages) and focus heavily on proving a single novelty claim to reviewers, they often omit critical implementation details, local conventions, and diagnostic advice. The Research Handbook exists to bridge this gap. It serves as a self-contained tutorial and reference manual for students, maintainers, and future researchers.

---

## Explanation

### 1. Handbook Structure
The handbook is divided into four thematic volumes:

| Volume | Title | Focus | Chapters |
|---|---|---|---|
| **Volume I** | Foundations | Problem setting and queueing substrates | 1. MCP and the tool-serving layer<br/>2. The latency cliff<br/>3. Opaque gateways limitations<br/>4. Queueing and control theory |
| **Volume II** | Architecture & Implementation | Deep dives into code structures | 5. System topology<br/>6. Data plane mechanics<br/>7. Control plane algorithms<br/>8. Calibrating the digital twin |
| **Volume III** | Evaluation | Methodology and evidence | 9. Validation gates ledger<br/>10. Experiment analysis (E1–E13)<br/>11. Statistics & threats to validity |
| **Volume IV** | Lab, Deployment & Future | UI systems, ops, and roadmap | 12. The React Research Lab<br/>13. Local and container ops<br/>14. Limitations and future paths |

---

### 2. How to Use the Handbook

#### For New Contributors
If you are new to the project or to QoS queueing models in general:
1. Start with **Volume I (Foundations)** to understand the unidentifiability problem and queueing knee formulas.
2. Review **Volume II (Architecture & Implementation)** to trace how virtual tags and capacity semaphores are implemented in code.
3. Every chapter in Volume II ends with **"Links to the Implementation"** boxes indicating the exact file paths and line ranges governing the described components.

#### For Researchers Evaluating the System
If you are running benchmarks or reproducing paper results:
1. Study **Volume III (Evaluation)** to understand the Go/No-Go validation gate criteria (G0–G7).
2. Consult Chapter 10 for results interpretation, confidence interval calculations, and baseline comparisons.
3. Read Chapter 11 to understand how non-parametric statistics (Mann–Whitney U, Cliff's $\delta$) are calculated to ensure reproducibility.

---

### 3. Building the PDF
The handbook is written in standard Markdown and compiled to a high-quality PDF using a dedicated build pipeline.

#### Option A: Local WeasyPrint (Preferred)
Generates a professional, greyscale-styled PDF with a cover page, page numbering, and dynamic Table of Contents:
```bash
# Install native rendering libraries on macOS
brew install pango

# Install Python rendering packages
.venv/bin/pip install markdown weasyprint

# Compile the handbook
make handbook
```
*(This triggers `handbook/build_pdf.py` which compiles Markdown files into HTML and invokes WeasyPrint).*

#### Option B: Pandoc Fallback
If WeasyPrint dependencies are unavailable, the build pipeline falls back to Pandoc:
```bash
pandoc 00-front-matter.md vol*/*.md --toc --number-sections -V documentclass=report -o MCP-QoS-Handbook.pdf
```

---

## Examples

### Running the Compilation
To compile the PDF from the repository root:
```bash
make handbook
```
Upon successful compilation, the PDF will be generated at:
`handbook/MCP-QoS-Handbook.pdf`

---

## Notes
> [!NOTE]
> The generated PDF file `MCP-QoS-Handbook.pdf` and the build script artifacts are gitignored. This ensures that the repository remains clean, while allowing developers to easily rebuild the document locally after modifying text files.

---

## Related Pages
* [Research Paper](Research-Paper.md) — Academic contributions and research questions.
* [Developer Guide](Developer-Guide.md) — Coding conventions and repo structures.
* [Theory](Theory.md) — Analytical queueing equations described in Volume I.

---

## Navigation Footer
[<- Previous Page: Research Paper](Research-Paper.md) | [Home](Home.md) | [Next Page: Dashboard](Dashboard.md)
