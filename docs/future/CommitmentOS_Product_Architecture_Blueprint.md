

---

## Source document page 1

COMMITMENTOS


The coordination layer
for enterprise AI agents
Product strategy, target architecture and evolution blueprint

 THE THESIS

 A domain-neutral core for governed operational memory, extended through
 configurable domain packs and accessed by agents through MCP and APIs.


Prepared as an investor-facing product blueprint
Version 1.0 | 30 December 2026
Based on the current CommitmentOS demo repository and design artefacts


                 COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 2

How to use this document
This blueprint is deliberately explicit about the difference between the existing demo, the proposed product
and the work that remains. It is intended to support product decisions, investor conversations and a future
engineering programme. It is not a claim that the proposed platform already exists.


Contents
1.   Executive summary
2.   1. Product definition and positioning
3.   2. Existing demo: baseline and gaps
4.   3. The product suite
5.   4. Domain architecture: universal core, variable packs
6.   5. Target logical architecture
7.   6. Identity, authentication and authorisation
8.   7. Data architecture and record lifecycle
9.   8. Agent and developer experience
10. 9. Integration framework: optional, controlled and later
11. 10. Governance, safety and trust
12. 11. Non-functional requirements
13. 12. Commercial strategy and go-to-market
14. 13. Competitive landscape and differentiation
15. 14. Roadmap: demo to product
16. 15. Risks, assumptions and mitigations
17. 16. Investor narrative
18. 17. Decisions required before implementation
19. Appendix A. Illustrative domain pack manifest
20. Appendix B. Glossary


                    COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 3

Executive summary
CommitmentOS is a coordination, memory and governance layer for organisations operating multiple AI
agents. It gives agents a shared, governed understanding of work that crosses team boundaries:
commitments, ownership, decisions and rationale, constraints, plans, exceptions and hand-offs.

The current repository demonstrates the core thesis in a focused customer-operations scenario: four
departmental agents share memory; the server checks permissions and business rules; approvals are
separated from agent actions; and an auditor can inspect the history. The product opportunity is to turn that
domain-specific demonstration into a configurable platform.


Executive summary
CommitmentOS is a coordination, memory and governance layer for organisations operating multiple AI
agents. It gives agents a shared, governed understanding of work that crosses team boundaries:
commitments, ownership, decisions and rationale, constraints, plans, exceptions and hand-offs.

The current repository demonstrates the core thesis in a focused customer-operations scenario: four
departmental agents share memory; the server checks permissions and business rules; approvals are
separated from agent actions; and an auditor can inspect the history. The product opportunity is to turn that
domain-specific demonstration into a configurable platform.
 PRODUCT THESIS

 The system of record for cross-agent operational context: what has been committed,
 who owns it, why it was decided, what constraints apply, and what must happen next.


The platform should not hard-code 'promises', 'complaints', 'invoices' or 'patients' as universal concepts.
Those are domain vocabulary. The universal platform should provide durable records, relationships,
lifecycle, identity, policy enforcement, approvals, audit and agent interfaces. Domain packs define the
vocabulary and rules for each industry or workflow.

Integrations are an optional capability, not a prerequisite for value. A customer can begin by connecting
agents directly to CommitmentOS. Connectors later enrich context from CRM, ERP, ticketing, HR, engineering
or other systems.


1. Product definition and positioning
1.1 The problem
AI agents are increasingly deployed by function: sales, support, finance, engineering, operations and
compliance. Each agent may have access to its own tools and local conversation context, but cross-functional
intent is fragile. A promise made in one interaction may not reach billing. A complaint already owned by one
team may trigger a duplicate offer. A decision may survive as an action but lose its rationale. A preference or
constraint may not reach the next agent. A new action may conflict with a plan another team is executing.

Traditional business systems record transactions and formal objects. Agent conversation memory records
local context. Agent-to-agent messaging can coordinate a moment. None of these alone guarantees that


                    COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 4

important cross-team context is durable, discoverable, attributable, governed and checked before
consequential actions.


1.2 What CommitmentOS is
CommitmentOS is a shared operational context and governance service for multi-agent organisations. It is
accessed by agents and applications through MCP and APIs. It stores structured, linked records that matter
beyond one agent or one team, and applies policy at the point of read, write, approval and action.


1.3 What it is not
     Not a replacement for CRM, ERP, ticketing, HRIS, project management or transaction systems.
     Not merely a vector database, chat-history store or long-term memory plugin.
     Not an autonomous agent framework or model provider.
     Not a mandatory integration hub: external connectors are optional adapters.
     Not a universal ontology that forces every industry into the same business vocabulary.


1.4 Positioning
    RECOMMENDED CATEGORY

    Cross-agent coordination and governance infrastructure for enterprise AI.


A concise investor-facing description: 'CommitmentOS helps organisations deploy AI agents across teams
without losing the promises, ownership, decisions, constraints and accountability that connect their work.'


1.5 Product principles
     Domain-neutral core; domain-specific meaning belongs in packs.
     Structured facts and provenance before opaque summarisation.
     Enforce policy on the server, not in agent prompts.
     Human approval for defined high-impact or cross-owner actions.
     Model- and agent-framework-agnostic interfaces.
     Integrations add context and action reach; they do not define the product.
     Explainable outcomes: every important decision can be traced to records, policy and actor.


2. Existing demo: baseline and gaps
The current repository is a working proof of concept, not a production SaaS product. Its strongest asset is that
it demonstrates a real coordination pattern end to end rather than only describing a memory abstraction.


2.1 What the demo already demonstrates
     One MCP server used by multiple departmental agents.
     Shared graph-backed records for promises, handling, decisions, learned preferences, plans and notes.
     Links between records, agents, teams, people and business objects such as customers, orders, invoices
      and tickets.
     Server-side identity mapping, write permissions, ownership checks, conflict checks, reason requirements,
      version checks and approval thresholds.
     Idempotent writes, optimistic concurrency and event/refusal history.
                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 5

      Human approval through a separate route rather than an agent-accessible approval tool.
      Read-only auditor role and a console that exposes team chats, shared memory, approvals and execution
       traces.
      A domain pack for customer accounts, with seeded Ovenly/Nimbus data and example tools.


2.2 What is still demo-grade
    Area                                     Current demonstration                         Product-grade evolution
                                                                                           OAuth/OIDC, tenant-aware principals,
                                             Fixed bearer tokens mapped to demo
    Identity                                                                               service identities, key rotation and
                                             agents
                                                                                           lifecycle management
                                                                                           Hard tenant isolation, tenant
    Tenancy                                  Single demo company and seeded data           provisioning, quotas, residency and
                                                                                           tenant-scoped keys
                                                                                           Managed persistence, backups,
                                             Neo4j Community local deployment;
    Data                                                                                   migrations, retention, encryption,
                                             seeded stand-ins
                                                                                           restore and scale testing
                                                                                           Versioned domain-pack manifest,
                                             One customer-accounts pack with fixed
    Domain model                                                                           schema registry, lifecycle and policy
                                             record kinds
                                                                                           contracts
                                                                                           Optional connector framework,
                                             India Post lookup and local file; seeded
    Integrations                                                                           credentials vault, sync/webhook
                                             systems
                                                                                           patterns and action safeguards
                                                                                           Hosted control plane, telemetry, SLOs,
    Operations                               Local console and run logs                    incident response, admin and support
                                                                                           workflows
                                                                                           Threat model, secure OAuth resource
    Security                                 Demo tokens and local approvals               server, tenant isolation, audit integrity
                                                                                           and independent review
                                                                                           Packaging, pricing, onboarding, support,
    Commercial                               Demo scope
                                                                                           legal and buyer validation


The repository should be treated as evidence of the product thesis and a source of reusable concepts. It
should not be described as already having production-grade authentication, multi-tenancy, integrations,
enterprise compliance or hosted operations.


3. The product suite
The proposed suite is a platform with a small number of coherent product surfaces. The core service is the
invariant engine; packs define business semantics; interfaces make it usable; integrations are optional.
    Product surface                          Purpose                                       Primary users
                                             Identity context, record lifecycle,
    CommitmentOS Core                        relationships, policy, approvals, audit       Platform admins, agents, developers
                                             and retrieval
                                             Define business objects, memory types,
                                                                                           Solution architects, domain experts,
    Domain Pack Studio                       lifecycles, roles, policies, validation and
                                                                                           partners
                                             prompts
                                             MCP and API access, tool discovery,
    Agent Gateway                            scoped identities, rate limits and policy-    Agent builders and AI platforms
                                             aware responses
                                             Tenant setup, agent registry, pack
    Operations Console                       configuration, approvals, memory              Admins, managers, auditors
                                             explorer, audit and usage
    Insights & Assurance                     Trace decisions, explain policy               Operations leaders, risk and compliance
                         COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 6

                                          outcomes, detect stale commitments,
                                          measure cross-agent coordination
                                          Connect source systems and action
    Connector Framework (optional)        endpoints with controlled sync and    IT and integration teams
                                          write-back


3.1 Core capabilities
      Identity and principal registry: humans, agents, service accounts, teams and roles.
      Generic record engine: typed records with schema validation, lifecycle and provenance.
      Relationship engine: links records to people, teams, business entities, other records and external
       references.
      Policy engine: read/write/transition/action rules with explicit deny and approval outcomes.
      Approval orchestration: human decisions, delegated authority, expiry and revalidation.
      Audit ledger: append-only events for writes, reads where required, approvals, refusals and actions.
      Context retrieval: scoped, explainable retrieval by entity, relationship, time, status and policy.
      Agent interface: MCP tools, prompts/resources where appropriate, and stable APIs.


3.2 Domain Pack Studio
A domain pack is a versioned configuration and extension bundle. It defines the language of a domain
without changing the core engine. Initially, packs should be authored by the product team and trusted
implementation partners; self-service authoring can follow after validation.

      Entity definitions: Customer, Case, Project, Patient, Work Order, Contract, Deployment, etc.
      Record types: Promise, Complaint, Task Ownership, Decision, Risk, Preference, Dependency, Approval,
       Care Plan, Milestone, etc.
      Relationships: owns, affects, depends_on, supersedes, derived_from, approved_by, applies_to.
      Lifecycle: allowed states, transitions, required fields, expiry and closure semantics.
      Roles and permissions: which agent/team/human may create, view, update, close or approve.
      Policies: thresholds, conflict rules, escalation windows, segregation of duties and retention.
      Agent guidance: pack-specific tool descriptions, prompts and context selection hints.
      Validation and test fixtures: conformance tests and example scenarios.


3.3 Operations Console
      Organisation and tenant configuration.
      Agent/service identity registry and credential lifecycle.
      Pack catalogue, installation, configuration and version upgrades.
      Team, role, policy and approval setup.
      Memory explorer with provenance, relationship graph and lifecycle history.
      Approval inbox and delegated approver management.
      Audit search, policy refusal analysis and operational health.
      Usage, limits, billing and support diagnostics.


3.4 Insights & Assurance
This should evolve beyond a dashboard of records into an explanation layer: why an agent was allowed,
blocked or asked to seek approval; which records and policies influenced the result; what changed after a

                      COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 7

decision; and where commitments are overdue, conflicting or orphaned. Insights should be descriptive first.
Automated recommendations and risk scoring should be introduced only after customers can validate their
precision.


4. Domain architecture: universal core, variable packs
4.1 The key abstraction
Do not model the platform around a fixed list of business-specific commitment kinds. Model a generic
governed record (or 'operational memory item') with a type declared by a domain pack. The core
understands common metadata and operations; the pack defines semantic meaning.
 UNIVERSAL RECORD ENVELOPE

 record_id · tenant_id · pack_id/version · type_id · schema_version · subject/entity
 references · owner principal/team · creator principal · status · timestamps · expiry ·
 sensitivity · provenance · version · idempotency key · payload


The core can validate the envelope, enforce generic lifecycle and policy hooks, manage relationships and
record events. The pack validates its payload and supplies domain-specific transitions and conflict rules.


4.2 Illustrative domain packs
 Domain                                  Example record types                      Distinctive policies
                                         Complaint, Case Ownership, Promise,       Duplicate handling, service-level timers,
 Customer operations                     Refund Decision, Customer Constraint,     compensation thresholds, contact
                                         Escalation                                restrictions
                                         Incident, Task Ownership, Technical       Change windows, incident severity,
 Software engineering                    Decision, Dependency, Release             code-owner approval, release freeze
                                         Commitment, Risk Acceptance               conflicts
                                                                                   Consent, role-based access, sensitive
                                         Care Plan, Follow-up, Handover,
 Healthcare operations                                                             data minimisation, clinical authority
                                         Consent, Clinical Escalation
                                                                                   and audit
                                         Work Order, Site Constraint, Contractor
                                                                                   Permit checks, sequencing conflicts,
 Construction/project delivery           Commitment, Inspection, Dependency,
                                                                                   safety approvals, contractor authority
                                         Milestone
                                         Exception, Reconciliation Decision,       Segregation of duties, materiality
 Financial operations                    Payment Hold, Control Attestation,        thresholds, evidence requirements and
                                         Approval                                  immutable audit


4.3 Pack contract
A pack should declare: unique identifier and semantic version; compatible core API range; entities and
schemas; record types; relationship types; lifecycle transitions; policy modules; permissions; approval routes;
tool definitions; prompts/resources; connectors (optional); migration steps; retention classification; and a
conformance test suite.

Avoid allowing arbitrary pack code to run with unrestricted access inside the core process. Start with
declarative manifests plus sandboxed or separately deployed policy extensions. Sign and verify published
packs. Pin pack versions per tenant, support staged upgrades and provide rollback/migration checks.


                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 8

4.4 Cross-pack interoperability
Different packs may refer to shared generic concepts such as person, organisation, asset, work item, location
and external reference. Use a small canonical reference layer and explicit mappings, not a giant universal
enterprise ontology. A pack may extend a canonical concept but should own its domain-specific semantics.

For example, a Healthcare pack's 'follow-up' and a Customer Operations pack's 'case follow-up' may share a
generic task reference but must not be forced into identical policy or lifecycle behaviour.


5. Target logical architecture
The target should be modular, API-first and deployable as a hosted multi-tenant service or as a
dedicated/private installation. The first commercial architecture can be a modular monolith with clear
service boundaries; microservices should be introduced only when scale, isolation or team ownership
justifies them.
                                           HUMAN USERS / AGENT BUILDERS / AUDITORS
                                                                                 |
                                                         Operations Console / SDKs
                                                                                 |
                                                       API & MCP EDGE / GATEWAY
                                            OAuth resource server · tenant resolution
                                             rate limits · scopes · request correlation
                                                                                 |
                                                +-----------------------+-----------------------+
                                                   |                   |                   |
                               Agent Interface         Admin & Control Plane                Connector Edge
                               MCP / REST / SDK          tenants · agents               optional adapters
                                       |             packs · policy                  webhooks / sync
                                                +-----------------------+-----------------------+
                                                                                 |
                                                          DOMAIN RUNTIME / CORE
                                   Record engine · relationship graph · lifecycle engine
                                   policy evaluation · approval orchestration · retrieval
                                 event/audit ledger · provenance · idempotency/versioning
                                                                                 |
                                               TENANT DATA & PLATFORM SERVICES
                                  Graph/relational store · event store · cache · object store
                                 secrets vault · search index · telemetry · key management
                                                                                 |
                                 EXTERNAL SYSTEMS (OPTIONAL, CUSTOMER-CONTROLLED)
                                           CRM · ERP · ITSM · HRIS · email · project tools


5.1 Control plane vs data plane
Control plane manages tenants, users, agents, packs, policies, quotas, configuration, billing and operational
administration. Data plane handles tenant-scoped MCP/API requests, context retrieval, writes, approvals and
audit events. This separation supports a shared SaaS control plane with pooled or dedicated tenant data
planes.


                  COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 9

5.2 Recommended deployment evolution
      Pilot: single-tenant deployment with managed database, hosted MCP endpoint and basic admin console.
      Early SaaS: pooled control plane and tenant-isolated logical data partitions, with explicit isolation tests
       and per-tenant encryption controls where feasible.
      Enterprise: dedicated data plane or customer VPC/private cloud option, customer-managed keys and
       configurable residency.
      Regulated/on-prem: only when validated demand justifies the operational burden; do not promise this as
       a launch feature.


5.3 Technology choices
The current Python/FastMCP implementation is a reasonable prototype base. Preserve the conceptual
interfaces rather than assuming every current library is the final platform choice. A pragmatic initial stack
could retain Python for the core runtime and MCP server, use PostgreSQL for
tenant/configuration/transactional metadata, and use a graph store only where relationship traversal
materially benefits the product. A graph database is not mandatory for every tenant or pack.

Use a durable event/audit store, Redis or equivalent for cache/ephemeral coordination where justified, object
storage for evidence/attachments, a secrets manager for connector credentials, and OpenTelemetry-
compatible traces/metrics/logs. Select vendors after a workload benchmark and security review rather than
locking the investor story to a particular database.


6. Identity, authentication and authorisation
Authentication should be designed as a first-class platform capability. OAuth 2.1 and OpenID Connect are the
recommended direction for a hosted service, with the exact MCP authorization profile and client flows
implemented according to the current MCP specification and client compatibility requirements.


6.1 Principal types
      Human user: interactive sign-in via OIDC Authorization Code with PKCE.
      Agent identity: a registered workload principal, with its own client identity and limited scopes.
      Service identity: connector or backend service with narrowly scoped credentials.
      Approver identity: human principal with explicit approval authority; never inferred from the requesting
       agent.


6.2 Authorisation model
Use layered authorisation: OAuth scopes for coarse API/tool access; tenant and resource policy for isolation;
role/attribute-based policy for domain permissions; and pack-defined business rules for lifecycle, ownership,
thresholds and cross-team conflicts. A valid token does not mean an action is allowed.
    Control                                                    Example
                                                               Verify issuer, signature, expiry, audience/resource and
    Authentication
                                                               authorised client
                                                               Derive tenant from trusted identity mapping; never trust a
    Tenant resolution
                                                               tenant_id supplied in tool arguments
                                                               memory:read, memory:write, approval:request,
    Scopes
                                                               admin:configure
    Role/attributes                                            Agent is assigned to Finance team; human is an approver for

                        COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 10

                                                            a specific business unit
                                                            Finance cannot reverse a Customer Care decision without
    Domain policy
                                                            required approval
                                                            Before sending invoice or placing hold, evaluate linked
    Action guard
                                                            records and current policy


6.3 Approval integrity
      Approvals are human actions performed through a separately authenticated user session.
      An agent cannot approve its own request or impersonate an approver.
      Approval requests capture target record version, proposed action, reason, evidence and expiry.
      At approval time, revalidate target version, permissions, policy and current state.
      Record approver identity, timestamp, decision, rationale and resulting action in the audit trail.

Machine-to-machine OAuth client credentials may be appropriate for registered workloads where supported
by the MCP client ecosystem. Some agent clients may instead require an interactive delegated flow. Support
multiple compatible flows while keeping identity and policy semantics consistent.


6.4 Security baseline
      Short-lived access tokens, key rotation, revocation and client lifecycle management.
      Strict token audience/resource binding; issuer and signature validation; no token forwarding to unrelated
       services.
      Tenant isolation tests across reads, writes, graph traversals, caches, search and background jobs.
      Secrets vault and encrypted connector credentials; no secrets in prompts, logs or pack manifests.
      Rate limiting, abuse controls, input validation, SSRF protections for connectors and outbound network
       allowlists.
      Tamper-evident audit storage, retention controls, backups and restore tests.
      Threat modelling, dependency scanning, penetration testing and incident response before production
       claims.


7. Data architecture and record lifecycle
7.1 Canonical record envelope
Every domain record should share a stable envelope while its payload remains pack-defined. The envelope
enables common search, lifecycle, security, audit and analytics.
    Field group                                             Illustrative attributes
    Identity                                                record_id, tenant_id, pack_id, type_id, schema_version
                                                            entity references, external system references, relationship
    Subject
                                                            edges
                                                            created_by, owning_team, accountable_principal, approver
    Accountability
                                                            references
                                                            status, created_at, updated_at, due_at, expires_at, closed_at,
    Lifecycle
                                                            closure_reason
                                                            sensitivity, policy labels, visibility, retention class, approval
    Governance
                                                            state
    Concurrency                                             version, idempotency_key, correlation_id
    Provenance                                              source channel, source event, evidence references,


                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 11

                                                               confidence/verification state
                                                               pack-defined structured fields; avoid opaque free text as the
    Payload
                                                               only representation


7.2 Lifecycle model
Do not impose one universal state machine on all record types. The core provides lifecycle primitives—draft,
active, pending approval, completed, superseded, withdrawn, expired and archived—while packs may define
or map domain-specific states and permitted transitions.


7.3 Provenance and evidence
     Who created the record and under which agent/human identity.
     Which conversation, external event, tool call or source record caused it.
     Whether it was explicitly confirmed, inferred by an agent, imported or human-verified.
     Which policy and pack version validated it.
     Which records and evidence were used in an approval or action.
     Whether a later record superseded or corrected it; preserve history rather than silently overwriting.


7.4 Retrieval model
Retrieval should be deterministic and explainable first: by tenant, entity, relationship, type, status, owner,
time window, due date and policy visibility. Semantic search can supplement discovery but must not be the
authority for permissions, current status or conflict decisions. Every returned item should carry provenance
and access decisions.


7.5 Retention and deletion
Define tenant-configurable retention by record class and jurisdiction. Support legal hold, export, correction,
redaction where legally required, and deletion workflows. Audit retention and business-record retention may
differ. The product must not promise immutable storage in a way that conflicts with applicable deletion
obligations; use tamper-evident controls and carefully designed redaction/tombstone mechanisms.


8. Agent and developer experience
8.1 The agent interaction loop
                                              1. Agent receives a task or event
                                                                 |
                                          2. Authenticate as a registered principal
                                                                 |
                                          3. Resolve relevant entities and context
                                                                 |
                                       4. Read policy-filtered records and constraints
                                                                 |
                                   5. Decide whether to proceed, ask, record or escalate
                                                                 |
                                  6. Submit proposed record/action with idempotency key
                                                                 |
                                7. Core validates schema, authority, ownership and conflicts

                    COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 12

                                                              |
                               8. If needed: human approval -> revalidation -> execution
                                                              |
                            9. Append event/audit evidence and return explainable outcome


8.2 MCP and API design
MCP should be the first-class agent interface because the demo already proves the pattern and it is a natural
integration surface for agent clients. Keep business operations in stable domain-independent primitives
where possible, and let packs expose typed tools or tool templates. Also provide REST/SDK interfaces for
admin consoles, integrations and non-MCP applications.

   Tool responses should be typed, bounded and explicit about status, record IDs, version and next action.
   Refusals should be machine-readable and explain which rule fired, without leaking restricted records.
   Separate read, propose, approve and execute operations.
   Provide idempotency keys for writes and expected-version checks for updates.
   Expose pack/version metadata and tool schemas to clients.
   Version APIs and tools; maintain backward compatibility and deprecation windows.


8.3 Agent framework neutrality
Do not bind the platform to one LLM, model vendor, agent framework or orchestration approach. The server
enforces the rules regardless of whether the caller is built with LangGraph, CrewAI, an internal runtime, a
commercial agent platform or a direct MCP client.


8.4 Human experience
The console should help humans understand and govern the shared operational context, not become another
chat application. Its primary jobs are configure, inspect, approve, investigate, correct and measure. Chat can
remain an optional entry point.


9. Integration framework: optional, controlled and later
Integrations are valuable but should not define the product's first value proposition. CommitmentOS can
create value when agents explicitly write and read shared operational context. Connectors make adoption
easier by importing trusted context and coordinating actions with systems of record.


9.1 Connector patterns
   Read-only context connector: fetch a CRM customer, ticket, project or asset when an agent requests it.
   Event ingestion: subscribe to webhooks or event streams and create/update linked context records.
   Scheduled sync: reconcile selected fields and detect drift or stale records.
   Action connector: execute a system-of-record action only after policy evaluation and, where required,
    approval.
   Evidence connector: attach source references or documents without copying unnecessary sensitive
    content.


                  COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 13

9.2 Connector contract
Each connector should declare its identity, supported objects/events/actions, scopes, rate limits, retry and
idempotency behaviour, data mapping, sync direction, conflict handling, credential type, tenant
configuration and health checks. Connector actions must pass through the same policy and audit layer as
agent-originated actions.


9.3 Build order
Start with a small number of read-only connectors selected from a validated design partner's stack. Add event
ingestion next. Write-back/action connectors should come later because they carry higher operational and
security risk. Do not build a large catalogue before confirming the first repeatable use case.


10. Governance, safety and trust
10.1 Policy as executable product
The most defensible product capability may be the ability to express business rules as executable, inspectable
policy. Policies should be testable, versioned, attributable and explainable. The system should return allow,
deny, require-approval or needs-more-information outcomes.


10.2 Human-in-the-loop boundaries
      Define actions by impact, reversibility, financial exposure, sensitivity and regulatory consequence.
      Require approval for high-impact, cross-owner, exceptional or policy-overriding actions.
      Make approval authority explicit and separate from the agent that proposed the action.
      Support emergency break-glass only with narrow scope, justification, expiry and post-event review.
      Never treat a model's confidence statement as a substitute for authority or evidence.


10.3 Audit and explainability
For each material action, reconstruct: principal, tenant, request, context records returned, policy version,
decision result, approval chain, external action result and event IDs. Redact sensitive fields according to
access policy. Audit views must not create a side channel that exposes data a user cannot otherwise access.


10.4 Assurance roadmap
      Document data flows, threat model and security controls before pilot.
      Establish secure SDLC, dependency management, code review and release controls.
      Complete independent penetration testing before general availability.
      Develop privacy, retention, subprocessor and incident-response documentation.
      Only pursue SOC 2, ISO 27001, HIPAA or other certifications/attestations when ICP and buyer
       requirements justify the investment; never imply certification before it exists.


11. Non-functional requirements
    Dimension                                               Target design requirement (to validate)
                                                            Define pilot and GA SLOs; isolate control-plane outages from
    Availability
                                                            tenant data-plane operations where practical


                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 14

                                                             Fast policy/context reads for agent loops; establish p50/p95
 Latency
                                                             targets from representative workloads
                                                             Strong consistency for authority, lifecycle transitions,
 Consistency                                                 approvals and conflict checks; eventual consistency only for
                                                             non-critical derived views
                                                             Load test by tenants, agents, records, graph degree,
 Scale
                                                             concurrent writes and hot entities
                                                             Idempotent retries, bounded timeouts, circuit breakers,
 Resilience
                                                             durable queues for asynchronous work
                                                             Tenant isolation, least privilege, encrypted transport/storage,
 Security
                                                             secrets management, auditability
                                                             Export tenant records, policies, pack manifests and audit
 Portability
                                                             evidence in documented formats
                                                             Structured logs, metrics, traces, health checks, backup/restore,
 Operability
                                                             migration and incident runbooks
                                                             Accessible console and approval flows; keyboard support and
 Accessibility
                                                             clear status language


These are design requirements, not existing service-level commitments. Numerical SLOs should be set after a
pilot workload is measured.


12. Commercial strategy and go-to-market
12.1 Initial customer profile
Start with organisations deploying multiple agents across customer-facing or operational workflows, where
cross-team hand-offs create measurable rework, customer friction, financial leakage or control risk. The most
plausible first wedge is customer operations/service delivery because the current demo already demonstrates
a coherent story and measurable failure modes.

Do not launch horizontally across every industry. Validate one workflow with one design partner, then test
whether the core abstractions transfer to a second domain. Healthcare and financial services may be
attractive later but carry higher privacy, assurance and regulatory burdens.


12.2 Buyer and champion
 Role                                                        Likely concern
                                                             Reliability, operating cost, risk reduction, cross-functional AI
 Economic buyer: COO / CIO / Chief Digital or AI Officer
                                                             deployment
 Technical buyer: Head of AI Platform / Enterprise
                                                             Integration, security, deployment, observability, extensibility
 Architecture
 Business champion: Customer Operations / Service Delivery   Duplicate work, missed commitments, inconsistent customer
 leader                                                      treatment
 Risk stakeholders: Security, Privacy, Compliance, Legal     Data access, audit, retention, approvals and accountability


12.3 Packaging hypothesis
 Package                                                     Indicative scope (pricing to validate)
                                                             One workflow, one domain pack, limited agents/users, defined
 Pilot
                                                             success metrics, guided onboarding
                                                             Hosted tenant, core platform, selected pack(s), agent gateway,
 Team / Business
                                                             console, standard support and usage allowance

                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 15

                                                                   Advanced identity, granular policy, audit/export, multiple
    Enterprise                                                     packs, higher limits, premium support and deployment
                                                                   choices
                                                                   Dedicated data plane, customer-controlled networking/keys
    Private / Regulated
                                                                   and bespoke assurance; only if demand supports it


Pricing should align to value and cost drivers without penalising useful adoption. Candidate dimensions:
platform/tenant base fee, active agent identities, governed operations or record volume, and premium
packs/connectors. Avoid charging per token as the primary metric because model usage is often purchased
elsewhere and is not the product's core value.


12.4 Value metrics
      Reduction in duplicate handling, duplicate credits/refunds or conflicting actions.
      Percentage of material commitments with an owner, due date and evidence.
      Time to resolve cross-team hand-offs and escalations.
      Reduction in policy violations or actions blocked before execution.
      Approval turnaround time and percentage of approvals with complete rationale.
      Agent task success rate where shared context is required.
      Operational cost per successfully coordinated workflow.


12.5 Design-partner validation
Run a paid or tightly scoped pilot with a single high-value workflow. Establish baseline metrics before
deployment. Compare the workflow with and without CommitmentOS. Require a real operational owner,
access to representative agents and a clear success threshold. A pilot is successful only if it changes outcomes,
not merely because the demo works.


13. Competitive landscape and differentiation
CommitmentOS sits across several adjacent categories rather than replacing one incumbent category.
Competitive analysis should be validated against specific vendors and buyer workflows before investor
circulation; the following is a category-level view, not a claim that no competitor offers these capabilities.
                                                                                        Potential gap CommitmentOS
    Alternative                               Strength
                                                                                        addresses
                                              Conversation/user/agent memory and        Cross-team ownership, policy-enforced
    Agent memory products
                                              retrieval                                 lifecycle, approval and action guardrails
                                                                                        Authority, record lifecycle, conflict
    Vector databases / knowledge stores       Flexible semantic retrieval and scale     rules, accountability and approval
                                                                                        semantics
                                              Deterministic process execution and       Agent-native shared context across
    Workflow / BPM platforms
                                              human workflows                           heterogeneous agent frameworks
                                                                                        Informal commitments, agent-
                                              Authoritative business transactions and
    CRM / ITSM / ERP                                                                    originated context and cross-system
                                              records
                                                                                        intent before action
                                              Tool calling, planning and multi-agent    Durable organisation-level state and
    Agent frameworks / orchestration
                                              coordination                              independent server-side governance
                                                                                        Persistent, searchable, attributable state
    A2A messaging                             Agent-to-agent communication
                                                                                        that survives the conversation


                          COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 16

13.1 Potential moat
      Domain pack ecosystem and tested policy templates.
      Operational graph of commitments, ownership, rationale, constraints and outcomes.
      Policy enforcement embedded at the agent action boundary.
      Audit and assurance evidence across agents and systems.
      Deep workflow learning from validated customer deployments.

The moat is not simply storing more memory. It is becoming the trusted coordination and governance
substrate that agents consult before acting and update after making commitments.


14. Roadmap: demo to product
The roadmap is outcome-based. It is not a commitment to fixed dates. Each stage has a decision gate; do not
move forward merely because features are complete.
    Stage                           Objective                      Key outcomes                     Exit gate
                                                                   Domain Pack spec, threat
                                                                                                    Two distinct domain
                                    Confirm the abstraction and    model, target user journey,
    0. Product definition                                                                           examples fit the proposed
                                    first wedge                    pilot workflow and baseline
                                                                                                    core without core changes
                                                                   metrics
                                                                   Identity abstraction, tenant
                                    Turn the prototype into a      boundary design, durable         Security review and
    1. Harden the current demo
                                    safe pilot foundation          schema/versioning, tests,        repeatable pilot deployment
                                                                   operational basics
                                                                   One customer, one pack,
                                                                                                    Customer validates
                                    Prove value in one real        agent onboarding, console,
    2. First design-partner pilot                                                                   measurable improvement
                                    workflow                       human approvals,
                                                                                                    and willingness to pay
                                                                   measurable outcome
                                                                   Tenant control plane,
                                                                                                    Second customer onboarded
                                                                   OAuth/OIDC, provisioning,
    3. Multi-tenant platform        Make onboarding repeatable                                      without bespoke core
                                                                   isolation, billing/usage, pack
                                                                                                    changes
                                                                   registry
                                                                   Second domain pack, pack
                                                                                                    New domain works without
                                                                   conformance tests,
    4. Domain pack expansion        Prove portability                                               domain logic leaking into
                                                                   migration/versioning,
                                                                                                    core
                                                                   partner authoring
                                                                   Read-only connectors, event
                                                                                                    Connectors reduce setup
    5. Connector framework          Reduce adoption friction       ingestion, credential vault,
                                                                                                    effort and improve outcomes
                                                                   controlled action adapters
                                                                   Dedicated deployment
                                                                                                    Security and procurement
                                    Support larger and regulated   options, assurance
    6. Enterprise readiness                                                                         gates passed for target
                                    buyers                         programme, SLOs, support,
                                                                                                    segment
                                                                   export/retention controls


14.1 What to build first
      Formalise the generic record envelope and domain-pack contract.
      Define identity and tenant abstractions before adding more business types.
      Preserve server-side policy checks and approval separation.
      Create a tenant-aware API/MCP boundary.
      Build one admin experience for identities, pack configuration, approvals and audit.
      Run a real pilot before broad connector development.


                         COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 17

14.2 What not to build yet
      A universal visual workflow builder.
      Dozens of industry packs before the first two are validated.
      A large integration marketplace.
      Autonomous policy generation or opaque risk scoring.
      Premature microservices or multi-database complexity.
      Broad claims of compliance, guaranteed prevention or fully autonomous governance.


15. Risks, assumptions and mitigations
    Risk / assumption                        Why it matters                              Mitigation / validation
    The problem is painful enough to pay     Shared memory can sound like                Interview buyers; quantify leakage,
    for                                      infrastructure without a budget owner       rework and risk; secure paid pilot
    Domain abstraction becomes too           A universal schema may lose business        Keep core envelope small; let packs own
    generic                                  meaning                                     payload, lifecycle and policy
                                             Third-party logic can compromise            Signed manifests, declarative rules first,
    Pack extensibility creates unsafe code
                                             tenants                                     sandboxed extensions and review
                                                                                         Compatibility matrix, conformance
                                             Different MCP clients support different
    Agent clients behave inconsistently                                                  tests, SDK samples and multiple
                                             auth patterns
                                                                                         supported OAuth flows
                                                                                         Tenant context from trusted identity;
                                             One customer's data exposure is
    Tenant isolation fails                                                               isolation tests across all paths;
                                             existential
                                                                                         independent review
                                                                                         Benchmark relational/graph
    Graph model becomes expensive or         A graph DB may be overkill for some
                                                                                         approaches; hide storage behind
    hard to operate                          workloads
                                                                                         interfaces
                                                                                         Read-only first; policy-mediated writes;
    Connector write-back creates risk        External side effects are hard to reverse
                                                                                         idempotency and human approvals
                                             Incorrect or stale records can cause bad    Provenance, confidence/verification,
    Memory quality degrades
                                             decisions                                   expiry, owner review and supersession
                                             Enterprise sales may stall at security      Build security baseline early; target one
    Compliance burden is underestimated
                                             review                                      segment; fund assurance deliberately
                                             Every pack/customer could require           Standard pack contract, reusable
    Product becomes services-heavy
                                             custom work                                 conformance suite, narrow initial ICP


15.1 Key assumptions to test
      Customers will pay for cross-agent coordination as a distinct infrastructure layer.
      Agents can reliably identify when a record should be written and when shared context must be checked.
      Domain packs can capture meaningful differences without bespoke core forks.
      Policy enforcement at the tool/action boundary is a stronger value proposition than memory retrieval
       alone.
      One workflow can show measurable economic or risk benefit within a pilot period.


                         COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 18

16. Investor narrative
16.1 The story
As organisations deploy more AI agents, the bottleneck shifts from making individual agents smarter to
making them operate coherently together. Agents increasingly act across departmental boundaries, but the
commitments, decisions, ownership and constraints behind those actions are fragmented across
conversations and systems.

CommitmentOS is building the shared coordination and governance layer for that world. It gives agents a
common, governed operational context and ensures that consequential actions are evaluated against what
the organisation has already promised, planned, decided and approved.


16.2 Suggested investor pitch
    ONE-LINER

    CommitmentOS is the coordination and governance infrastructure that helps
    enterprise AI agents act consistently across teams.


The first product wedge is customer operations, where missed promises, duplicate handling and conflicting
actions are easy to understand. The platform is designed to expand through domain packs that define the
vocabulary and rules of other workflows, while the core engine remains domain-neutral.

The current demo demonstrates the thesis: multiple agents share structured memory, server-side rules block
conflicting actions, human approvals remain separate from agent authority, and an auditor can reconstruct
what happened. The next milestone is not a bigger demo; it is a real design-partner pilot with measurable
operational outcomes.


16.3 What investors should see
      A clear problem and first buyer, not an abstract 'AI memory for everything' pitch.
      A working demo with a concrete before/after workflow.
      A credible architecture showing what is universal and what is domain-specific.
      A staged roadmap with explicit validation gates.
      A security and tenancy plan appropriate for enterprise infrastructure.
      A pilot pipeline and measured outcome before aggressive market-size or revenue claims.


16.4 Claims discipline
Do not claim production readiness, enterprise-grade security, regulatory compliance, multi-tenancy, broad
integrations, proven ROI, a defensible moat or customer traction unless independently substantiated. Treat
market size, pricing, adoption and performance as hypotheses until researched and validated.


17. Decisions required before implementation
    Decision                             Recommended starting position            What would change it
                                         Mid-market/enterprise customer           Buyer interviews reveal a stronger
    Initial ICP
                                         operations with multiple agents          adjacent workflow
    First pack                           Customer Operations / Service Delivery   Pilot partner has a more urgent,

                     COMMITMENTOS | PRODUCT & ARCHITECTURE BLUEPRINT | CONFIDENTIAL WORKING DRAFT


---

## Source document page 19

                                                                                         bounded workflow
                                              Generic governed record + relationships    Prototype proves the envelope is too