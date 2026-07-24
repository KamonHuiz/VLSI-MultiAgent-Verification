# Spec PDFs go here (not committed)

Drop protocol / DUT specification PDFs in this folder for the RAG pipeline to
ingest. **Spec files are git-ignored** (see the root `.gitignore`) because they
are often IP-sensitive — internal specs and specs derived from commercial
standards must not be pushed to the remote.

- Public reference spec used during development:
  **AMBA AXI (ARM IHI0022C)** — freely available from ARM. Download it and
  place it here as `IHI0022C_amba_axi_v2_0_protocol_spec.pdf`.
- Point the pipeline at this folder via `SPECS_DIR` in `.env` (defaults here).
