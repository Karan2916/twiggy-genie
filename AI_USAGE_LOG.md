# AI Usage Log

This log records AI assistance known from the project conversation and the
Milestone 6 work in this workspace. Earlier milestone-specific model/provider
versions and individual prompt logs were not recorded, so they are not inferred
or attributed here.

| Work area | AI assistance | Human/project validation |
| --- | --- | --- |
| Milestones 1–5 | The project used an AI coding assistant for architecture discussion and implementation of the dataset-backed backend, MCP tools, conversational agent, and React application, as reflected in the project work requests. | Existing tests and earlier verification results are summarized in the project README; those results are identified as prior milestone results rather than rerun Milestone 6 results. |
| Milestone 6 readiness | Copilot SDK in VS Code assisted with production configuration, readiness checks, the deterministic evaluation harness, container deployment templates, and project documentation. | The harness was executed against all 40 supplied intents using the actual local FastAPI application and official MCP SDK Streamable HTTP transport. Guardrail cases used deterministic model responses. |
| Evaluation model | A deterministic mock provider generated repeatable tool-call decisions for the offline evaluation; this is not a live LLM result and does not incur provider cost. | The report distinguishes this mode from `--mode live`; no live evaluation is claimed when credentials or a provider endpoint are unavailable. |

No API keys, bearer tokens, or real user credentials are recorded in this file.
