# Quollnet MCP

Standalone MCP gateway using the official `mcp==2.0.0` SDK.

The production process exposes two independent MCP resources while sharing the
same QAuth client, backend HTTP clients, and process:

```text
https://mcp.quollnet.com/mcp          existing Quollnet MCP
https://mcp.quollnet.com/cashflowpot  dedicated CashflowPot MCP
```

The existing `/mcp` tool surface is intentionally unchanged. CashflowPot's full
tool surface is registered only on `/cashflowpot`.

## Install

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

For the combined production-compatible application:

```powershell
.\.venv\Scripts\python.exe -m uvicorn combined_app:app --reload
```

The existing `app:app` entrypoint remains available when only the legacy
Quollnet MCP is wanted.

Local endpoints with the combined application are:

```text
http://127.0.0.1:8000/mcp
http://127.0.0.1:8000/cashflowpot
http://127.0.0.1:8000/health
```

Configuration is environment-based. Copy `.env.example` to `.env` and export
the values in your shell before starting Uvicorn.

Production-specific values include:

```text
MCP_RESOURCE_URI=https://mcp.quollnet.com/mcp
CASHFLOWPOT_MCP_RESOURCE_URI=https://mcp.quollnet.com/cashflowpot
QFLOW_BASE_URL=https://cashflowpot.com/api/
```

## Test

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Authentication and authorization

The Quollnet MCP OAuth token establishes the connected QAuth identity. For a
target application, the MCP exchanges that identity through QAuth for the same
normal application or user/unit token that the target application already
understands.

The two MCP resources use separate JWT audiences even though they share the same
QAuth source identity and token-exchange implementation:

```text
/mcp          aud=https://mcp.quollnet.com/mcp
/cashflowpot  aud=https://mcp.quollnet.com/cashflowpot
```

A token minted for one resource is not accepted by the other.

The MCP does not maintain a parallel application-permission model. Target
applications remain authoritative for their own roles, permissions, validation,
and persistence. qApp interprets its normal application roles; q_flow interprets
normal CashflowPot project/Unit permissions.

QAuth's canonical token-exchange design is maintained in:

`iqmia/q_auth/design-docs/mcp-authentication-implementation.md`

## qChecklists

Set `QCHECKLISTS_APP_ID` to the qChecklists application ID in QAuth to register
the eight checklist tools on the existing `/mcp` resource. The default
`QCHECKLISTS_BASE_URL` is `https://quollnet.com/chk`. Deploy the updated
qChecklists API before enabling these tools.

In QAuth, enable **Allow access through Quollnet MCP** for the qChecklists
registration. The target must be open or shared-key. Shared-key access requires
an active target membership. The gateway exchanges the connected user's
existing MCP access token for a qChecklists user token through QAuth. No
checklist service key or separate MCP login is used.

- Use `search_checklists` and `get_checklist` to find templates and their current revisions.
- Use `create_checklist` to save a private draft for a single inspection visit or stage.
- Use `update_checklist` for metadata and guidance, or `edit_checklist_items`
  for additions, edits, deletions and reordering by stable item ID.
- Use `validate_checklist` before `publish_checklist`. Pass the validated
  revision and explicitly choose public or private visibility.
- Use `unpublish_checklist` to withdraw a publication to a private draft
  before editing it again.

Use the latest revision for each write. If qChecklists reports a stale revision,
reload the template and review the changed content before retrying.

## QArticles

QArticles tools exchange the connected MCP identity for a normal qApp user
token. qApp therefore remains authoritative for article ownership, author/admin
permissions, validation, publication state, and persistence.

The MCP server advertises concise cross-tool workflow instructions to connected
models. These instructions guide tool sequencing; they do not grant permissions
or replace qApp validation.

Article-authoring rules are deliberately not duplicated in this repository.
Before creating or substantially rewriting a QArticle, the assistant should call
`get_article_authoring_policy` and follow the policy returned by qApp. The
canonical source is:

`iqmia/qApp/contracts/articles/article_authoring_policy.v1.md`

Important integration rules include:

- creating a QArticle creates an unpublished draft;
- `primary_article_topic` is separate from `article_topics`, which contains only
  additional topics;
- an existing article slug is preserved unless the user explicitly asks to
  change it, including grandfathered legacy slugs;
- targeted article requests should produce targeted edits rather than unrelated
  rewrites;
- qApp's lifecycle and health checks remain authoritative for publication
  readiness;
- MCP must not hard-delete QArticles or silently perform bulk link replacements.

## CashflowPot

The dedicated CashflowPot resource exchanges the connected MCP identity for a
normal CashflowPot app token for discovery/project creation and for a normal
CashflowPot Unit token for project-scoped operations. `q_flow` remains
authoritative for Unit permissions, validation, persistence, all calculations,
and returned KPIs.

CashflowPot financing facilities remain embedded inside the cashflow scenario so
the canonical JSON scenario is portable. The MCP exposes individual facility
tools only as convenience operations; those tools call q_flow's atomic facility
routes and never create a second facility persistence model.

The dedicated resource exposes the complete user-facing groups:

```text
Projects     list/get/create/update/delete/restore/hard-delete
Cashflows    get/results/create/update/delete/restore/hard-delete/import/export JSON
Activities   types/get/create/update/delete/restore/restore-many/hard-delete/deleted-list
Facilities   presets/list/get/add/update/delete/order
Exports      Excel
```

CashflowPot percentages are fractions (`0.10` means 10%) and backend period
indexes are zero-based. MCP tools forward source inputs and never reproduce the
financial calculation engine.

### Excel export

The Excel tool calls q_flow for short-lived signed download metadata. MCP does
not download or base64-encode the workbook. Opening the returned URL causes
q_flow to validate the signed token, load the current authoritative cashflow,
generate the XLSX in memory, and stream it to the caller. Generated workbooks
are not retained on either server.

### Production QAuth configuration

No new q_auth code is required. The existing QAuth MCP source application must
include this exact resource URL:

```text
https://mcp.quollnet.com/cashflowpot
```

The CashflowPot target application must continue to allow Quollnet MCP token
exchange (`allow_quollnet_mcp_exchange=true`). Application and Unit permissions
remain authoritative after exchange.

## QLedger

The same `combined_app:app` process can additionally serve the dedicated MCP at
`https://mcp.quollnet.com/qledger`. It exposes 57 named tools for units/members,
accounts/settings, transactions/reversals/posting, reports, records, shared
attachments and atomic document registration. Existing `/mcp` and `/cashflowpot`
tool sets remain separate.

Enable this optional endpoint in the deployment environment:

```dotenv
QLEDGER_ENABLED=true
QLEDGER_APP_ID=<the-existing-QLedger-QAuth-application-ID>
QLEDGER_BASE_URL=<the-deployed-QLedger-HTTPS-service-root>
QLEDGER_MCP_RESOURCE_URI=https://mcp.quollnet.com/qledger
QLEDGER_TIMEOUT_SECONDS=30
QLEDGER_MAX_FILE_BYTES=10485760
QLEDGER_MAX_BATCH_FILE_BYTES=20971520
```

The base URL can include the backend's deployment path prefix; the adapter appends
`api/...`. It must use HTTPS without credentials, query or fragment. Required
QLedger settings are checked only when enabled; disabled deployments continue
serving their existing MCPs. Restart the process after configuration changes.

In QAuth, register the exact `/qledger` MCP resource on the central gateway and
allow exchange into the QLedger target (`allow_quollnet_mcp_exchange=true`). The
current central exchange policy permits eligible open/shared-key targets; a
shared-key target requires existing active AppUser access. It excludes closed
and invite-only targets. Do not change those policies merely to make a failed
connection succeed. The deployed QLedger API must include the approved records
and shared-attachments implementation.

The first call for each MCP OAuth access token exchanges it for an ordinary
QEntries application token; subsequent calls reuse the in-memory user token.
Unit creation/loading supplies a unit token from QEntries, which the MCP stores
internally; accessing another unit loads it through QEntries (not another MCP
token exchange). Expiring application/unit tokens are refreshed through the
QEntries `/api/auth/refresh` backend endpoint. No mutation is automatically
retried following an authentication or transport error.

### Connected QLedger accounts

ChatGPT manages multiple OAuth-linked users for one plugin: select the
appropriate connected account, or add another one through ChatGPT's plugin
settings. Each request carries that selected connection's verified OAuth
bearer; the QLedger MCP never chooses users or handles account switching.

The authenticated, read-only `get_qledger_profile` tool is identified by
`_meta["openai/profile"]=true`. It returns the immutable QAuth user ID
(the validated OAuth `sub`) as `id`, plus `name` and `email` when available
in the verified claims. Its declared output schema matches the OpenAI
profile-tool schema and permits ChatGPT to label and deduplicate connections.
It performs no backend token exchange.

QAuth **already implements** `POST /oauth/exchange-token` for the backend
conversion from a valid MCP OAuth bearer to a QEntries user token. The existing
QLedger MCP client invokes that route automatically on first use (or a cache
miss); it never opens a login page for token exchange. QEntries subsequently
refreshes its own application/unit tokens with `/api/auth/refresh` as needed.
OAuth authorization UI appears on ChatGPT's initial account connection, when
adding another linked account, or during a reconnect/reauthorization required
by the OAuth layer.

This design has **no MCP logout tool, forced reauthentication challenge, or
SQLite revocation list**. Users disconnect, reconnect, or switch their
account through ChatGPT's built-in plugin Connected accounts controls.
The fallback strict revocation approach remains isolated in
`fallback/qledger-persistent-logout`.

QEntries validates signed token permissions locally (including invalidation
markers), while QAuth owns the initial exchange and unit/member administration.
No admin credential or model-supplied token is used. Every unit tool has an
explicit unit_id, and token-bearing unit responses are sanitized.

Roles bundle permissions: accountant prepares, controller posts, auditor reads,
and admin manages unit access. Admin does not automatically get accounting
posting authority; admin + controller is a valid combination. Actual token
permissions, including invite:member and journal:post/record:post, decide access.

Creation/reversal/link/upload/batch tools that require `idempotency_key` send it
to QLedger unchanged. After a lost response retry the same key, payload and
original file bytes. There are no automatic mutation retries. An unkeyed mutation
timeout has an unknown outcome: inspect state before resubmitting. A 409 review
conflict requires reloading and reviewing changes; the adapter never substitutes
fresh versions/hashes or silently enables a period-lock override.

Transaction posting requires its reviewed version and exact reviewed_evidence.
Record posting requires its reviewed version, reviewed_records descendant-version
map and reviewed_attachments hashes for the full subtree. Atomic
operations support a new journal, optional records/files and explicit links;
post flags remain explicit, and existing records that may post carry their
reviewed source evidence. QLedger enforces posting, immutable content, protected
links, parent-derived file access and recursive orphan cleanup. Generic records
have caller-defined finite JSON data; approved unit-linked record schemas can
validate templates and instances independently. QLedger does not render layouts.

File uploads use ChatGPT file references, advertised with `openai/fileParams`.
The `file` object requires `download_url` and `file_id`; `mime_type` and `file_name`
are optional, and `filename` is an optional compatibility alias. Missing names use
`upload.bin`. No AI-facing upload accepts base64. The adapter validates trusted
OpenAI file hostnames, resolves only public addresses, pins the checked address
while preserving TLS verification, disables redirects/proxies and sends no backend
credentials to the file host. It downloads original bytes with per-file and batch
bounds, then forwards multipart content. Atomic operation `files` is an ordered
list matching `operation.attachments`; backend multipart part names are unchanged.
Default limits are 10 MiB/file and 20 MiB/operation, configurable lower.

For a link, `get_qledger_attachment` returns metadata including `protected_url`
without transferring bytes. This URL requires authentication. Explicit public
sharing uses `create_qledger_attachment_share` with `expires_in` (default 3600,
range 60..604800 seconds); revoke it with `revoke_qledger_attachment_share`.
For inspection, `download_qledger_attachment` returns original bytes as an embedded
resource with filename/hash metadata. The resource reader
`qledger://units/{unit_id}/attachments/{attachment_id}` checks current authorization
on every read. Never append bearer tokens to a URL or call protected URLs public.

The file schema follows the [official OpenAI file input contract](https://developers.openai.com/plugins/reference#define-file-inputs),
verified 22 October 2026: all four supported properties must be declared, and only
`download_url` and `file_id` are required inside each file object.

Binary-resource rendering and chat-file upload integration depend on the client.
Before live acceptance, verify a real small invoice upload and PDF/image download
in the intended client. Automated SDK/ASGI tests verify the protocol adapter with
controlled upstreams; they do not prove ChatGPT rendering or production access.

Design, route-to-tool inventory and implementation plan are under
`docs/superpowers/{specs,plans}/2026-10-17-qledger-mcp-*`.

### Record templates and reversible posting (21 October 2026)

Requires QEntries migration `0004` and its corresponding API. The dedicated server
registers 56 tools, including `unpost_qledger_record`. Accounting journals
remain permanently posted. Non-issued record unposting requires `record:post`, the current
version, and no posted record/journal/line parent. It affects only that record.
Posting or linking beneath a posted record also protects all record descendants;
review their versions and attachment hashes before submitting the request.

`is_template` is available in record create/PATCH/query and atomic records.
Use the ordinary type (`invoice`, `quotation`) for both templates and instances,
with the flag distinguishing them. Copy preserves the flag. Link adopted templates
to the unit and resolve document aliases from its catalog. `relation` remains a
caller-defined descriptive label. Template family/design version selection and
document composition are client responsibilities; attach issued PDFs for exact
reproduction. The rendering tools below call QEntries, which delegates to QTypeset.

### Document design and PDF rendering

Deploy the matching QEntries PDF API before using these tools. Configure
`QTYPESET_API_KEY` and optional `QTYPESET_BASE_URL` on the QEntries server, never
in this gateway or ChatGPT. There is no local PDF engine or fallback generator.
Deploy the matching attachment sharing and atomic issuance backend API and its migration before enabling these workflows.

`get_qledger_document_design_guidance(unit_id, include_schema=true)` loads advisory
design defaults and the native v2 schema. Typography, restrained table styling,
plain issued-by/to blocks without section bars, images and pagination are covered.
User design preferences override these defaults within QTypeset capabilities.

The AI saves a complete native document in `record.data.rendering` (or directly
in `record.data`), with historical values and any image attachment bindings in
`record.data.rendering_assets`. Native asset `file` names map to authorized
QEntries attachment IDs. QEntries sends original PNG/JPEG bytes as multipart.

`render_qledger_record_pdf` always produces a DRAFT preview, even for posted
records. Unsaved previews default to embedded PDF bytes. With `save_to_record=true`
and a stable key, it saves a watermarked `draft_pdf` and defaults to
`response_mode=metadata`, returning download metadata without transferring the PDF.
Set `response_mode=binary` only when byte inspection is wanted. Posting the record
does not turn a saved draft preview into an issued document.

`issue_qledger_record` is the separate final action: with the exact reviewed
version, descendant versions, attachment hashes and a stable idempotency key,
QEntries atomically renders the final PDF, preserves its checksum and posts the
record and evidence. It returns `record_id`, `version`, `attachment_id`, `filename`,
`content_type`, `sha256`, `protected_url`, `verification_url` and `status`. No binary
transfer is needed for links. Optional `issuer_name` snapshots a display name;
`unit_id` determines issuer scope. Use `get_qledger_issued_document` later for the same preserved link/verification
metadata and current status without rendering or binary transfer. `update_qledger_document_status`
sets terminal `cancelled`/`superseded` status with an exact version and a required
reason (max 1000 characters); it preserves the PDF/evidence and requires
`record:view` + `record:post`. An identical status/reason retry is idempotent.
Issued records cannot be unposted. Accounting
journals remain a separate explicit workflow. Filter attachment lists by
`relation=issued_pdf` for exact historical copies or `draft_pdf` for previews.

Use party/contact Records linked to customer/vendor/partner accounts and contracts;
snapshot reviewed party values into issued documents. Find templates by ordinary
document type and `is_template=true`. Keep document numbering separate from journal
posting and never invent local tax treatment. Upload real OCR/extracted text as a separate `.txt` attachment linked to the original
attachment (`linked_to_object=attachment`, its ID, `relation=text` or `ocr`). Preserve
optional original ID/hash and extraction provenance in a companion Record; attachment
metadata has no arbitrary data field. Never overwrite original evidence bytes.

After deploying both services, refresh the testing plugin's tool catalog at the
configured `/qledger` endpoint. Test QAuth login/unit selection, guidance/schema,
an image-bearing preview, saving/retrying and PDF download in ChatGPT. Automated
tests cover mocked upstream APIs; live credentials and ChatGPT's binary-file
presentation still need that acceptance check.

### Product catalogs and business lines

QEntries companion branch `feature/product-catalog-lines` adds `search_qledger_products(unit_id, query)`
with exact-SKU or literal SKU/description search and structured found/multiple_matches/not_found/invalid
responses. Missing catalog items require user confirmation before creating a product or using ad_hoc.
Products remain generic Records with unit-unique case-sensitive data.sku and in-place versions.
Invoice/purchase_order/quotation instances store stable line_id, catalog/ad_hoc discriminator,
Decimal amounts and resolved product snapshots under data.lines, separately from data.rendering.
The backend revalidates all posting/issuance paths; final PDFs use the canonical line projection.
Deploy the QEntries backend migration `0008` before this MCP branch, then refresh connector tools.
No QTypeset API change is required. See QEntries docs/products-and-lines.md for the payload and money policy.

## QSupport (optional)

Set these environment variables:

```dotenv
QSUPPORT_APP_ID=<registered QSupport QAuth app UUID>
QSUPPORT_BASE_URL=https://support.quollnet.com
QSUPPORT_TIMEOUT_SECONDS=15
QSUPPORT_PUBLIC_ENABLED=true
QSUPPORT_PLUGIN_URL=
```

The existing authenticated `/mcp` resource gains QSupport tools when
QSUPPORT_APP_ID is set: list authorized apps, get/update safe settings, view
AI usage, create/edit/publish knowledge (including overview), search/read
conversations, queue human replies, add notes, pause/resume/escalate/resolve/
reopen and review failed/uncertain delivery. Enable **Allow access through
Quollnet MCP** for QSupport in QAuth. Each private request exchanges the
connected identity for a QSupport app token; QSupport enforces current
membership and roles. Mailbox credentials, connection testing and attachments
remain in the QSupport browser interface.

With QSUPPORT_PUBLIC_ENABLED=true, run `combined_app:app` to expose the
separate anonymous MCP resource at https://mcp.quollnet.com/support.
Its only tools are list_support_apps, get_support_app, search_support_knowledge
and get_support_article. No bearer exchange, writes, customer tickets or AI
provider call. QSupport must have public help enabled on each app and publish
customer-safe knowledge. A public help guide is at
https://mcp.quollnet.com/support-help. Set QSUPPORT_PLUGIN_URL to the approved
public plugin URL once available; the guide links to it. Until then, users
need a compatible MCP client that permits adding a no-auth server. Configure
reverse-proxy rate limiting on /support and QSupport's /api/public/apps before
public rollout. Apply the QSupport migration and deploy the backend first.
