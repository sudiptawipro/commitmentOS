# CommitmentOS — Product experience (text edition)

This is a text-first companion to the interactive product experience. It preserves the narrative and explanatory copy; diagrams, animation and interactive behaviour are not represented in this Markdown edition.

CommitmentOS — Helping AI assistants work together
COMMITMENTOS
The problemArchitectureOnboardingMemoryDomain packsRoadmap
Explore the flow ↘
A plain-English product story · How it works · Examples
Agents can work alone.
They must think together.
CommitmentOS is a shared place where a company's AI assistants can keep track of important things: what was promised, who is handling the work, why a decision was made, and what must happen next.
Explore the platform ↓Watch a workflow unfold ↗
One core for every business↳ Custom packs for each kind of work↳ A standard connection for AI assistants
CommitmentOSShared memory + clear rules
↗
Sales agentPromises & plans
◎
Service agentCases & ownership
◇
Finance agentControls & decisions
⌘
Engineering agentTasks & dependencies
One shared memory · Many AI assistants · Many kinds of business
A simple way to think about it
Think of it as a shared team notebook—with a helpful referee.
You do not need to know how AI or software works to understand the idea.
📘
One shared notebook
When one team makes a promise, records a decision or takes responsibility, the important detail is saved so the next team can find it.
🛡️
A referee that checks the rules
Before an AI assistant takes an important action, CommitmentOS checks what the company has already agreed and whether the assistant is allowed to proceed.
🏢
Different notebooks for different work
A hospital, a bank and a customer service team need different information. Each can use its own work pack while sharing the same basic engine.
A few technical names appear later in the page. Each is explained in everyday language as it comes up.
01 · Why this exists
Every agent is getting smarter.
The organisation is still fragmented.
Companies are starting to use AI assistants in Sales, Support, Finance and other teams. The problem? Each assistant may know only its own part of the story. Important details get lost between teams.
01
A promise gets forgottenSales promises free installation. Finance cannot see that promise and adds a charge to the bill.
×
02
Two teams do the same workSupport is already helping a customer. Sales does not know and offers another refund or discount.
×
03
Nobody remembers why a decision was madeA customer receives a goodwill credit. Later, someone cancels it because the reason was never recorded.
×
04
One team's action disrupts another team's planFinance puts an account on hold while Sales is working on an important renewal.
×
The missing layer is not another chatbot. It is durable, attributable context with rules at the point of action.
A simple cross-team storyWhen teams cannot see the same information
09:10 · Sales
Sales agent“We’ll include installation at no charge.”
The promise remains in the sales conversation.
11:25 · Finance
Finance agentInvoice generated with an installation fee.
Finance cannot see the promise.
11:26 · Result
Customer receives conflicting information.
The problem happens in the gaps between teams.
↓
With CommitmentOSWhen everyone shares the context
09:10 · Sales
Shared recordPromise saved with owner, scope, value and source.
11:25 · Finance
Policy checkInvoice action is checked against the live promise.
11:26 · Result
A conflicting action is stopped or sent to the right person to approve.
◈
Platform capability
A shared record of important work
Important details stay available after a chat ends or work moves to another team. Each detail is linked to the customer, order, case or project it concerns.
⌁
Platform capability
Checks before an action happens
The system checks who is allowed to do something, whether another team is already handling it, and whether a manager must approve it. It does not rely on an AI assistant simply remembering the rules.
◎
Platform capability
A clear history of who did what
For important actions, the company can see who made the record, where the information came from, who approved it and what changed.
02 · Product architecture
One universal engine.
Different business brains.
Every company gets the same basic engine. A company then chooses a pack that describes its work—for example customer service, software projects or healthcare. Each pack defines the information to remember and the rules to follow.
⌘How AI assistants connectMCP · APIs · SDKs · prompts and tool contracts04
▦Domain packsEntities · record types · lifecycle · policies · approval rules03
◈CommitmentOS coreIdentity · memory engine · relationships · governance · audit02
⇄Optional connectorsCRM · ERP · ITSM · HRIS · project tools · external events01
Selected architecture layer
How AI assistants connect
The connection point used by AI assistants and business apps to look up shared information, save important updates and ask for approval.
MCP server and stable API surface
Agent and service identity attached to every request
Typed responses with record IDs, versions and next actions
Design note: the agent framework and model should not determine the organisation's authority model.
Reference logical architectureTarget-state proposal · Not current implementation
People usersAdmins · Managers · Approvers · Auditors
Agent buildersInternal agents · Partners · Agent platforms
Enterprise ITSecurity · Architecture · Operations
↓   ↓   ↓
Operations Console · SDKs · Admin APIsTenant setup · Pack installation · Policy configuration · Manager approvals · Audit · Usage
↓
Agent GatewayMCP / REST · token checks · scopes · throttling
Control PlaneTenants · principals · packs · configuration
Connector EdgeOptional sync · events · controlled actions
↓   ↓   ↓
The CommitmentOS engine
Identity & authorityRecord lifecycleRelationship graphPolicy evaluationManager approval workflowContext retrievalProvenanceAudit ledgerConcurrencyEvent processing
↓
Tenant data services
Record & graph store
Audit / event store
Cache & search
Secrets & evidence
Control plane
Manages organisations, identities, pack versions, policy configuration, quotas and billing.
Data plane
Handles each tenant's reads, writes, policy checks, approvals and auditable actions.
Companies can start by connecting their AI assistants directly. They can link other business software later, when it is useful.
03 · How a company joins
From “we want to use it”
to a governed agent network.
A company signs up, creates its private workspace, adds its people and AI assistants, chooses a pack for its work and connects its assistants. This is the proposed sign-up journey.
01Create company workspace
02Set up secure sign-in
03Add teams and AI assistants
04Choose a work pack
05Set the rules and approvals
06Connect the AI assistants
How sign-up could work
Create the company workspace
A company administrator creates a private workspace. This keeps that company\'s information separate from every other company. The administrator is the first person allowed to manage it.
Company nameNorthstar Services
Private workspacenorthstar.commitmentos
Data locationSelected at setup
At this point, the company has its own private space. No business information has been copied in, and no AI assistant has access yet.
← PreviousNext step →
04 · End-to-end operating model
Watch one business commitment
travel through the platform.
For example, Sales promises a customer free installation. Later, Finance prepares the bill. Before the bill is sent, CommitmentOS checks the shared record and spots the promise.
One commitment · Multiple agents · One governed outcomeReady to begin · Step 0 of 5
STEP 01✓Agent authenticatesThe Sales assistant signs in so the system knows which company and team it belongs to.
STEP 02✓Context is checkedIt looks up the customer, the order and any important notes it is allowed to see.
STEP 03✓Commitment is recordedThe promise is saved with who made it, who owns it, what it applies to and where it came from.
STEP 04✓Finance checks firstFinance checks the bill. CommitmentOS compares it with the promise.
STEP 05✓Outcome is auditedThe bill can go ahead, be stopped, or be sent to a manager for approval.
▶ Run the journey↺ ResetIllustrative workflow; the sequence is animated for explanation.
Ready when you are.See how a simple promise is saved and checked before another team acts.
05 · What the memory actually stores
Not a transcript.
A structured record of what matters.
CommitmentOS is not meant to keep every word of every conversation. It keeps the useful details that could change what another person or AI assistant does. The chosen work pack decides which details matter.
Customer service · Service PromiseREC-00841 · v3
Free installation for Order #SO-2048
Who added itSales Agent · sales-01
Who is responsibleSales Team
What it relates toNorthstar / SO-2048
Current statusActive · In force
What was agreedInstallation fee waived
Where it came fromConversation · confirmed
Manager approvalSales Manager · approved
When it endsOrder completion + 30d
Saved and available to approved AI assistants
⌖
What it is aboutLinks to the specific customer, order, ticket, project or domain entity.
♙
Who is responsibleCreator, owning team, accountable person and authorised approver are distinct relationships.
◷
When it appliesStatus, effective dates, due dates, expiry and lifecycle transitions.
✳
Why it existsReason, provenance, source event, evidence and verification state.
⚖
How it is governedVisibility, sensitivity, policy result, approval history and version.
Details every record sharesDetails specific to this kind of workHistory of what changed
This is an example, not a finished technical specification. The idea is to save the important facts and enough evidence to explain them—not entire conversations by default.
06 · How memory connects
Context is useful because
records are connected.
For example, a promise is linked to the customer and order it concerns. When Finance checks an invoice for that order, it can find the promise. In the same way, an engineering decision can be linked to the software release it affects.
TENANTNorthstar Services
TEAMSales
TEAMFinance
AGENTsales-01
AGENTfinance-01
GOVERNED RECORDService promise · active
BUSINESS ENTITYOrder SO-2048
APPROVALSales Manager
01
Each company has its own private spaceEach company's people, AI assistants, information and rules stay in its own workspace.
02
Who added it and who owns itThe history shows who added the information and which team is responsible for it.
03
What the information is aboutLink it to the real thing it concerns: a customer, case, order, software release, asset or project.
04
Manager approval and event historyKeep a record of who approved a change and what happened afterwards.
The graph is a relationship model, not a requirement to use one specific database for every deployment.
07 · One platform, many domains
Different industries.
Different memory. Same engine.
A hospital, a software company and a customer service team do not work in the same way. Each gets its own set of information and rules, while the shared engine underneath stays the same.
Customer operationsSoftware engineeringHealthcare operationsConstructionFinancial operations
Example work pack
Customer service
Help Sales, Support and Finance share customer promises, complaints, responsibilities and important preferences.
Examples of things it remembers
ComplaintCase ownershipService promiseCustomer constraintRefund decision
Examples of rules
Duplicate handlingCompensation thresholdContact windowEscalation SLA
Teams that may use it
Sales · Customer Care · Finance · Service Operations · Auditor
What makes this work area different
Before anyone offers a refund or takes action, the teams should be able to see who is already helping the customer and what has already been promised.
These are illustrative product opportunities, not existing domain implementations. Healthcare and financial use cases require additional privacy, assurance and regulatory design.
08 · Identity and governance
Know who is asking.
Know what they are allowed to do.
First, the system checks who is signing in. Then it checks what that person or AI assistant is allowed to see or change. Finally, it checks whether the action follows the company's rules.
♙
PeoplePeople sign in
OIDC login for administrators, managers, approvers and auditors. Manager approval authority is assigned explicitly.
⌘
AI assistants and connected servicesAgents get identities
Every agent or service has a registered principal, credentials, tenant association and limited scopes.
⚿
What they can accessScopes + roles + policy
Access is limited by the person's role, the company workspace and the rules for the selected work pack.
✓
Manager approvalPeoples authorise
Important actions—or actions that affect another team's work—can be sent to a manager. The system checks everything again before carrying them out.
Security design rule: the tenant must be resolved from a trusted, validated identity—not from an untrusted tool argument. Agents must never be able to approve their own requests. Production implementation must follow the current MCP authorisation profile and client compatibility requirements.
09 · How other companies connect
Start with agents.
Add systems when useful.
A company can get started by connecting its AI assistants directly to CommitmentOS. Later, it can connect tools like Salesforce, Jira or SAP to bring in useful information or carry out approved actions.
◫
CRMAccounts · contacts · opportunities
▤
ITSM / SupportCases · incidents · escalations
▧
ERP / FinanceOrders · invoices · holds
◈
CommitmentOSShared memory · policy · audit
Optional connector framework
⌘
EngineeringTasks · releases · dependencies
♙
HRIS / WorkforcePeople · teams · assignments
✉
Email / CollaborationEvents · evidence · notifications
Available on day one
Connect AI assistants directly
The company registers each AI assistant and connects it to its private CommitmentOS address. The assistants can share important information straight away—even if no other business software is connected.
Add when needed
Bring in information
CommitmentOS can look up selected details from the company's existing software, such as a customer record or support case. It can use those details without taking over that system.
Later capability
Take approved actions
Later, updates from other systems can arrive automatically. CommitmentOS can also send changes back—but only after the right checks and approvals.
Integration is an adoption accelerator, not the product's prerequisite. Build the connector framework after validating the core workflow with a design partner.
10 · The human control surface
Give operators a place to
configure, inspect and intervene.
This is the company's control room. Managers can see which AI assistants are connected, review shared information, approve requests and check what has happened.
COMMITMENTOS / NORTHSTAR WORKSPACE
Northstar workspace
◈   Overview
♙   Agents & teams
▦   Domain packs
⌁   Shared memory
✓   Manager approvals
◎   Audit & insights
⚙   Settings
Company name overviewIllustrative console
08Registered agents
02Installed domain packs
03Manager approvals awaiting review
Recent shared context
Service promise · SO-2048 Active
Incident owner · INC-921 In progress
Release freeze · REL-3.4 Active
Customer contact window Verified
Policy & approvals
Refund exceeds threshold Review
Cross-team plan conflict Review
All agent identities Healthy
This is a picture of what the future product could look like. It is not a live product screen; the names and numbers are examples.
11 · From demo to platform
Prove the abstraction.
Then scale the product.
The demo shows the basic idea working. The next step is to try it with a real company, learn what helps, and make sure it is safe before adding more features.
0Current baseline
The demo we have today
Four team AI assistants share information. The system checks rules, sends some decisions to managers and keeps a history for review.
Exists today
1Design
A reusable work-pack design
Agree on a common way to describe each work pack, its information, its rules and how it changes over time.
Next
2Harden
Private company spaces and secure sign-in
Give every company its own protected space. Add secure sign-in and reliable data storage.
Foundation
3Validate
Try it with one real company
Choose one real business problem, measure how it works today, then see whether CommitmentOS improves it—and whether the company would pay for it.
Proof of value
4Platform
Make sign-up easy for more companies
Let new companies sign up, choose a work pack, add their AI assistants and manage everything themselves.
Scale
5Expand
Support more kinds of work
Test a second kind of work, then add links to popular business software when customers need them.
As demand proves
12 · Product positioning
Not another agent memory store.
A trusted coordination substrate.
Companies will still use their CRM, finance, support and project tools. They will still choose their own AI assistants. CommitmentOS sits between them, helping those assistants share important details and check the rules before acting.
What companies keep using
A company keeps using the software it already relies on: customer records, finance systems, support tickets and project tools. CommitmentOS does not replace them.
What CommitmentOS adds
A shared view of promises, responsibilities, decisions and limits—plus checks that can stop two teams from working against each other.
Potential moat: the combination of domain pack ecosystem + governed operational graph + policy enforcement + audit evidence. This is a hypothesis to validate through customer deployments, not an established moat today.
The investment thesis
As agents multiply,
coordination becomes infrastructure.
We are building a shared place where AI assistants from different teams and providers can see the important details, follow the company's rules and avoid working against each other.
Back to the beginning ↑View current demo repository ↗
“The next challenge is not just building agents that can act. It is building organisations in which those agents can act together—without forgetting what the organisation has already promised, decided or approved.”
Demonstrated
What the demo already does
The demo shows several team assistants using shared records. It can check rules, ask a manager to approve certain actions and show an auditor what happened.
Proposed
What we want to build
A product that many companies can sign up for, each with its own private space, its own work packs, secure AI assistant connections and a simple management screen.
To validate
What we still need to prove
We need to prove that companies really need this, that it saves time or prevents costly mistakes, that it is secure, and that customers are willing to pay.
Important: this page describes the product we want to build. The current demo is not yet a finished business product. Production security, multiple-company hosting, live software connections, certifications and customer results still need to be built and proven.
A few words explained
Small glossary. No technical background needed.
These terms may appear in product and software discussions. Here is what they mean in everyday language.
AI assistant
A software helper that can read information, answer questions and carry out tasks for a person or team.
Work pack
A ready-made set of information and rules for a particular kind of work, such as customer service or software delivery.
Secure sign-in
A way to check who is connecting, much like signing in to your bank or work account.
Standard AI connection
A common way for different AI assistants to use the same tools, without needing a separate custom connection for each one.
Company workspace
A private area for one company. Its people, AI assistants, information and rules are kept separate from other companies.
Audit history
A record of what happened: who added information, who approved a change and what the system did next.
© CommitmentOS · Product & architecture vision · 30 December 2026Prepared from the current demo repository and product blueprint · Where it came from demo ↗