# AEROTEST OPS Cloud

The cloud deployment configuration is maintained on the `main` branch. AEROTEST OPS provides a six-agent TestOps workflow with a public simulated demo and a protected Flask Live workspace.

## Cloud staging

- **Frontend:** Vercel static demo built from the original HTML, CSS and ES modules by `scripts/build_vercel_frontend.mjs` (`vercel.json`).
- **Backend:** [Render staging](https://aerotest-ops-cloud-staging-ouie.onrender.com), deployed from the Dockerfile and Render blueprint. [Protected Live workspace](https://aerotest-ops-cloud-staging-ouie.onrender.com/live).
- **Security:** No provider credentials are stored in Git or Vercel. Owner sign-in and external integrations require Render-side secret configuration. Live execution remains on the Render origin; the public demo uses simulated data.
- **Storage:** Free Render staging is ephemeral, can sleep, and is not production persistence.
- [Cloud architecture](CLOUD_ARCHITECTURE.md) · [Cloud configuration](CLOUD_CONFIGURATION.md) · [GitHub Actions](GITHUB_ACTIONS_GUIDE.md) · [Deployment report](DEPLOYMENT_REPORT.md)

---

## AEROTEST OPS | Final Windows release

The root MASTER_PRD.md supplies Copilot project context. Integration Center lists 16 scoped checks. Use the current sidecar manifest for this release. For the current full run and focused corrections, use the [final verification record](verification/final28.json). Earlier receipts are historical. [Enterprise provisioning checklist](ENTERPRISE_PROVISIONING.md)

**Historical baseline regression**  252 passed, 309 subtests passed in 1076.52s (0:17:56).

**28 December 2026 · Single-operator loopback deployment · Python 3.12**

AEROTEST OPS turns a prompt or approved source into a reviewed test design, automation, browser execution, native reports and defect triage. Live uses Flask, SQLite and local browser modules. Demo contains simulated data. A new installation starts without the operator's runs or credentials.

| Task | Start here |
|---|---|
| Verify the package, install or roll back | [Windows installation guide](COMPANY_LAPTOP_SETUP.md) |
| Review results and limits | [Acceptance tracker](ACCEPTANCE_TRACKER.md) and [suite receipt](verification/regression.json) |
| Present the six-agent workflow | [Leadership walkthrough](DEMO_WALKTHROUGH.md) |
| Configure optional read-only Jira discovery | [Jira MCP contract](JIRA_MCP.md) |

## Live workflow

1. Choose an existing authorized website or register a profile in Websites & Vault. Inactive managed profiles can be saved for planning. They cannot authorize discovery or execution.
2. Use a prompt or select a Jira key. Review the permitted fields locally. Confirm the exact model, destination and story version before processing.
3. In Agent 02, keep the business outcome separate from executable checks. Choose the assertion type, observable target and values. A capture name can be used by later checks in the same test. Range checks include both bounds. Sorting requires two or more numbers. Record unresolved dependencies before Gate 1.
4. Review the exact test design and then the generated bindings. Only approved, observed controls may be used. Review Gate 2 independently. Changing a website, its scope or an upstream artifact requires fresh review.
5. Inspect native reports and BugHunter evidence. A failed check needs review before it becomes a product finding. Jira submission and outgoing mail require separate confirmation.

Use [local integrations](docs/PERSONAL_GUIDE.md), [Gmail](docs/GMAIL.md) and [notification status](NOTIFICATION_STATUS.md) for the optional personal services.

## Included corrections

- Repair can identify a previous passing selector for an otherwise identical test. It considers only an observed, compatible candidate from the same prompt-based run. The response must provide a complete selector pair and a diagnosis or abstain. A proposal still requires review. Apply invalidates Gate 2.
- The embedded preview for the pinned Allure viewer keeps preferences in memory. Report frames retain their opaque origin and existing content security policy. Native downloads and sealed evidence stay unchanged. A different viewer build requires a separate compatibility review.
- The Windows baseline includes spreadsheet round-trip handling for negative decimals and optional Jira MCP story-key discovery. REST is the default.

## Operating limits

Keep the server on loopback. Use only approved scopes. This kit grants no external access. Review the exact document and automation revisions at their respective gates. Never transfer Jira story content to a model without data-owner permission and a matching version-bound authorization. Permission to read an issue does not authorize a write, email, device operation or provider spend.

The ZIP contains application source, installation scripts, tests, documentation and a sanitized offline test fixture. Dependency caches, private evidence, operator databases and secret values are excluded. The fixture ZIP under release/n4_v2 is required by the inventory tests and contains no live service state. This release does not establish independent Windows installation or enterprise acceptance.
