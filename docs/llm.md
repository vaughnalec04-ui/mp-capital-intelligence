# Document intelligence and model adapters

The assistant combines local evidence retrieval, lookup of existing reviewed findings and an optional structured model call. Financial controls operate independently of the model. A missing credential, provider failure, ungrounded answer or disabled model leaves the local evidence experience available.

## What is agentic here

The original application used deterministic calculations and keyword retrieval; it made no model calls. This version adds a bounded **retrieve → synthesize → validate** workflow and optional document-review candidates. It uses one model call per operation. The application controls retrieval, source scope, context size, output validation and persistence. It does not expose payment, messaging, filesystem or enterprise-writeback tools to a model, and does not run a self-directed agent loop.

This structure is useful for cross-document interpretation and identifying questions for a reviewer. Arithmetic, contractual-rate comparisons, deduplication, workflow transitions and financial status remain explicit application logic. More autonomous planning should be considered only after authoritative datasets, permissions and measurable review outcomes are defined.

## Separation of responsibilities

| Module | Responsibility |
| --- | --- |
| `app/llm/config.py` | Read process configuration, keep credentials private and distinguish enabled from configured. |
| `app/llm/providers.py` | Translate one provider-neutral JSON-generation request to the selected HTTP API. |
| `app/llm/contracts.py` | Typed output contracts and the portable JSON-Schema subset. |
| `app/llm/prompts.py` | Versioned synthesis and candidate-review instructions. |
| `app/intelligence.py` | Retrieve scoped evidence, validate citations and quoted numbers, produce fallbacks and record non-content run metadata. |
| `app/intelligence_routes.py` | Validate HTTP inputs and expose the service to the UI and operations workspace. |

Adding a provider with another protocol requires an adapter at the transport boundary. Application controls, prompts, schemas and UI response contracts remain unchanged. Model capability and schema support still need validation for the chosen deployment.

## Configure a provider

Model assistance is **disabled by default**, even when a provider-specific key happens to exist in the environment. Explicitly select the provider to enable outbound model requests. Configure an approved account and deployment before using company documents. No credential is returned to the browser or committed to Git.

The launcher reads exported process variables; it does not automatically load `.env`.

```bash
export MP_LLM_PROVIDER="openai"
export MP_LLM_MODEL="YOUR_AVAILABLE_MODEL"
export MP_LLM_API_KEY="YOUR_SERVER_SIDE_KEY"
./run.sh
```

Use a secret-management mechanism for shared deployments. The placeholder values above are not working credentials or model selections.

| Provider value | API protocol | Credential fallback | Endpoint |
| --- | --- | --- | --- |
| `disabled` | No network request | None | None |
| `openai` | Responses with `text.format` JSON Schema | `OPENAI_API_KEY` | `https://api.openai.com/v1` |
| `anthropic` | Messages with `output_config.format` | `ANTHROPIC_API_KEY` | `https://api.anthropic.com/v1` |
| `gemini` | `generateContent` with JSON response schema | `GEMINI_API_KEY` | `https://generativelanguage.googleapis.com/v1beta` |
| `azure` | Azure OpenAI v1 Responses, API-key authentication | `AZURE_OPENAI_API_KEY` | Set `MP_LLM_BASE_URL` to the resource's `/openai/v1` base, or set `AZURE_OPENAI_ENDPOINT`. |
| `openai_compatible` | Chat Completions with strict `response_format` JSON Schema | `MP_LLM_API_KEY` | Set `MP_LLM_BASE_URL` to the approved server's API base. |

`MP_LLM_API_KEY` takes precedence over the provider-specific fallback. `MP_LLM_MODEL` is a model ID or, for Azure, a deployment name. Azure Entra/managed-identity credential acquisition is a future credential-provider extension; this implementation uses an API key.

| Setting | Default | Supported range |
| --- | --- | --- |
| `MP_LLM_TIMEOUT_SECONDS` | 30 | 2–90 seconds per call |
| `MP_LLM_MAX_OUTPUT_TOKENS` | 2500 | 256–8192 |
| `MP_LLM_MAX_CONTEXT_CHARACTERS` | 32000 | 4000–64000 literal source characters |
| `MP_LLM_MAX_PASSAGES` | 12 | 2–24 passages |
| `MP_LLM_ALLOW_LOCAL_HTTP` | false | Explicitly permits HTTP only for loopback endpoints; intended for a locally operated compatible model. |

Endpoints must use HTTPS unless loopback HTTP is explicitly enabled. Credentials, query strings, fragments and redirects are disallowed in endpoint configuration. External endpoint selection comes only from trusted process configuration, never a chat request or a source document. Requests are stateless; OpenAI/Azure requests set `store=false`. Account/provider retention policies still require separate review.

There is one request and no hidden provider retry or provider-switching fallback. A failure falls back to local evidence. This keeps latency and data destination predictable. Concurrent model work is bounded to one active request per local service instance; additional requests receive local evidence with a busy notice.

## Conversational contract

`POST /api/chat` accepts:

```json
{
  "question": "Which reference supports the overtime waiver?",
  "project": "alder",
  "history": [
    {"role": "user", "content": "Show the relevant invoice terms."}
  ]
}
```

History is limited to six user/assistant turns, 1,500 characters per turn. It is non-authoritative conversation context, not evidence. A request cannot supply a system message, an endpoint or a model credential. Each current answer uses freshly retrieved evidence IDs.

The response contains:

- `mode`, `answer`, `claims`, `citations` and `limitations`.
- Each claim's `citation_ids`, plus a `kind` describing source excerpt, existing reviewed finding or model interpretation.
- Each citation's real `source_id`, `document_id`, `filename`, `locator`, `quote`, applicable page/sheet/row metadata and local original-file links.
- `request_id`, `generated_at`, `provider`, `model`, `prompt_version` and a sanitized `fallback_reason` when applicable.

| Mode | Meaning |
| --- | --- |
| `model_synthesis` | Structured model interpretation passed the citation and numeric-literal checks. Reviewer judgment remains necessary. |
| `reviewed_answer` | Existing reviewed findings were selected by local matching and linked to indexed supporting inputs. No new model conclusion or financial recalculation occurred. |
| `evidence_only` | Literal indexed excerpts are displayed. This mode is useful without an LLM and after a model failure. |
| `insufficient_evidence` | No usable indexed support was found in scope. |

Project filters select project-associated evidence plus shared references. Reviewed findings can bring in their explicitly linked cross-document support. These are analytical scopes, not access-control boundaries; the application remains a local single-user pilot. The document corpus must be permission-filtered before implementing a shared deployment.

Retrieval spans the persistent library, not just the most recently uploaded invoice. It is bounded keyword retrieval and reviewed-source lookup, not a promise that every page has been semantically searched. Context windows use literal source text, and scanned pages still require indexed OCR. Contract applicability is not inferred merely from a search match or a more recent document date.

## Citation and output validation

The model supplies claims with evidence IDs and exact supporting quotes. Python validates the structured output and rejects unknown fields, invalid types, empty claim evidence, unknown evidence IDs, unsupported quotes and unsupported numeric literals. Whitespace is normalized when checking quote fidelity. A response cannot invent its own filename, page number, URL or citation location; those values come from the local index.

New financial arithmetic is not delegated to the model. Numeric literals in a model claim must be present in that claim's cited quotes. This protects against a class of unsupported numerical statements; it is not semantic proof that the interpretation or contractual applicability is correct. The UI labels model outputs as interpretations. Certain assertions of completed payment, confirmed fraud, verified savings and completed external actions are rejected. Free-form model caveats are not displayed as uncited factual claims.

Existing reviewed findings retain their scope and limitations. Their calculations may cite supporting source inputs rather than a single passage containing the final aggregate. A range or list of source locations opens the first cited location, with this limitation stated. If a reference is not indexed, it cannot become a model citation.

## LLM-assisted exception candidates

`POST /api/intelligence/review/{source_id}` accepts an optional project scope and returns candidate findings. The operations service calls the same `review_document()` method when model-assisted review is explicitly requested.

Each candidate has a description, severity, category, exact evidence, textual expected/observed descriptions and suggested next steps. It is always marked `methodology=llm_assisted` and `certainty=suspected`. The contract does not accept a model-authored amount, financial impact or savings figure. At least one supporting quote must be from the target document. An empty result means no supported candidate was produced from the reviewed excerpts; it does not certify compliance.

The candidate endpoint alone does not approve or resolve an exception. The operations workspace controls persistence, ownership, review status and audit events. A model cannot invoke those transitions.

## Failure handling and logs

Disabled or incomplete configuration, timeouts, authentication failures, rate limits, refusals, truncated or invalid JSON, duplicate JSON keys, non-finite values and failed grounding checks produce explicit fallbacks. Raw API errors are not shown because they may contain request data or credentials. Failed responses do not create fake findings.

SQLite `intelligence_runs` records request ID, timestamp, task, provider, prompt version, mode, passage/output counts, elapsed time, sanitized error code and available token counts. It does not retain source text, questions, conversation history, credentials or model chain-of-thought. The status endpoint distinguishes configuration from the result of the last live attempt; configuring a key is not reported as a verified connection.

## Verification and production dependencies

`tests/test_intelligence.py` exercises all five wire protocols with a fake HTTP transport, source navigation, scope filtering, exact quote checks, unsupported numbers, invalid structured data, model failure fallbacks, local reviewed answers, candidate grounding and metadata-only logging. It never contacts a live provider or sends company data externally.

The implementation is ready for a controlled provider-connection test, not a claim that every provider/deployment has been authenticated in this environment. Before shared operation, add authenticated identities and corpus permissions, approved credential management, provider-specific retention validation, representative answer evaluations, appropriate request quotas and operational monitoring. These are separate from the local financial validation and demonstration workflows.

## Primary API references

Wire formats were checked against these official sources on December 15, 2026:

- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs): Responses JSON output in `text.format`.
- [Anthropic structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs): Messages JSON output in `output_config.format`.
- [Gemini generateContent REST reference](https://aistudio.google.com/api-reference/generate-content/generate-content): JSON schema generation settings and response structure.
- [Azure OpenAI Responses](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses?view=foundry-classic): v1 base URL and API-key authentication.

Model availability and supported schema features depend on the deployment selected by the operator.
