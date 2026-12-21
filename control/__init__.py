"""Research controllers (guarded probe, probe and QPC variants).

The supported controller moved to `mcpqos.control` in 0.0.2. `control.qpc_controller`,
`control.estimator`, `control.optimizer` and `control.qnetwork_model` stay importable here as
aliases of the same modules, so experiments and `python -m control.qpc_controller` keep working.
"""
from mcpqos._compat import install

install()
