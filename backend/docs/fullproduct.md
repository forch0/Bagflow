# BagFlow --- AI-Powered Baggage Connection Recovery

> **Product specification \| Version 1.0 \| December 2026**\
> **Category:** Aviation operations technology / baggage recovery
> orchestration\
> **Product type:** B2B operational decision-support platform\
> **Status:** Portfolio-grade product concept; synthetic-data prototype\
> **Working tagline:** Detect the risk. Coordinate the recovery. Verify
> the outcome.

------------------------------------------------------------------------

## 1. Executive summary

BagFlow is an AI-powered baggage connection recovery platform that helps
airlines, airports and ground-handling teams identify checked bags at
risk of missing connecting flights and coordinate timely recovery
actions.

A connecting passenger and their checked bag move through several
operational systems and organisations. Flight schedules, arrival
estimates, baggage handling events, transfer-sortation events, loading
records and ground-handler task systems may be distributed across
different platforms. When a connection becomes tight, the people
responsible for recovering the bag may not have one shared, actionable
view of the situation.

BagFlow consumes authorised operational events, builds a time-aware view
of each transfer bag, estimates the probability that the bag will miss
its onward flight, and opens a recovery case when intervention may be
useful. It identifies the last confirmed event, highlights missing or
stale information, ranks cases by urgency and recovery feasibility,
recommends approved next steps, assigns operational ownership and
records whether the bag was loaded or required an alternative recovery
process.

BagFlow is not a baggage tracking system, a passenger chatbot or an
automated baggage-handling controller. It is a **recovery orchestration
and decision-support layer** that sits alongside existing airport and
airline systems.

### Product promise

Give operations teams an earlier, clearer and more accountable way to
recover transfer bags before a missed connection becomes a
baggage-delivery problem.

### The problem in one sentence

A bag can be physically moving through an airport while the operational
systems and teams responsible for its onward connection lack a
sufficiently timely, complete and shared picture to intervene
effectively.

------------------------------------------------------------------------

## 2. Problem and opportunity

### 2.1 The operational problem

A passenger arrives at an airport and has a connecting flight. Their
checked bag must be unloaded from the inbound aircraft, transferred
through the airport's baggage processes, sorted for the onward flight
and loaded before the relevant operational deadlines.

The connection can fail for several reasons:

-   The inbound flight arrives later than planned.
-   Unloading or transfer delivery takes longer than expected.
-   A bag has not reached the expected transfer area.
-   A scan or handling event is delayed, missing or malformed.
-   Transfer sorting is congested.
-   Ground-handling resources are constrained.
-   The onward flight's operational cut-off is approaching.
-   A bag's routing or flight association is inconsistent across
    systems.

A missed bag connection has consequences beyond the bag itself. The
passenger may arrive without their luggage. The airline may need to
trace and reflight the bag, arrange delivery, communicate with the
passenger and handle a complaint. Airport and ground-handling teams may
need to investigate which process or handoff failed.

Responsibility is often distributed across multiple parties. A useful
recovery process therefore needs to preserve the timeline and evidence
of each handoff rather than simply label a bag as late.

### 2.2 Why this is a real industry problem

IATA Resolution 753 establishes baggage-tracking obligations at key
points in the baggage journey: acceptance, loading, transfer and
arrival. It also emphasises custody changes and baggage information
sharing between journey partners. These tracking events provide an
important foundation for a recovery product.\
Source: [IATA --- Baggage
Tracking](https://www.iata.org/en/programs/ops-infra/baggage/baggage-tracking).

Heathrow's regulatory submissions describe missed baggage connections as
an interconnected operational issue. Its analysis identifies factors
including late inbound aircraft, late delivery from aircraft and bags
that reach system output in time but are not loaded. It notes that
performance depends on multiple airport stakeholders.\
Source: [UK CAA --- Heathrow Airport response to draft methodology,
December
2024](https://www.caa.co.uk/media/dcfg54gq/heathrow-airport-ltd-response-caa-h8-draft-methodology_december-2024.pdf).

The opportunity is not to claim that airports have no baggage
visibility. The opportunity is to create a focused operational layer
that turns fragmented events into owned, time-sensitive recovery work.

### 2.3 Who experiences the problem?

  -----------------------------------------------------------------------
  Stakeholder             Problem experienced     BagFlow value
  ----------------------- ----------------------- -----------------------
  Airline baggage         Limited time to         Prioritised
  operations              identify and recover    connection-risk cases
                          transfer bags           

  Airport operations      Disruption spans        Shared operational
                          several operational     picture
                          stakeholders            

  Ground handlers         Work arrives through    Assigned tasks and
                          fragmented channels and clear deadlines
                          changing priorities     

  Transfer-baggage teams  Missing or delayed      Last-known event and
                          events make it          investigation context
                          difficult to locate     
                          bags                    

  Customer service        Passenger enquiries     Verified status and
                          arrive before a         communication handoff
                          reliable operational    
                          update is available     

  Operations managers     Difficult to understand Root-cause and recovery
                          recurring causes and    analytics
                          process bottlenecks     
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 3. Product vision and principles

### Vision

Make baggage connection recovery a coordinated, measurable operational
process rather than a collection of disconnected investigations.

### Product principles

1.  **Operationally useful, not merely predictive.** Every risk signal
    should help a team decide what to investigate or do next.
2.  **Human-authorised action.** BagFlow recommends and coordinates.
    Authorised operational personnel remain responsible for
    consequential handling decisions.
3.  **Evidence before certainty.** A missing scan is not proof that a
    bag is physically missing.
4.  **Explainable risk.** Users should understand why a bag or
    connection was flagged.
5.  **Interoperability first.** Integrate with existing baggage, flight
    and handling systems instead of replacing them.
6.  **Accountability across handoffs.** Record who owned a case, which
    actions were taken and what evidence confirmed the outcome.
7.  **Graceful degradation.** When a source system is unavailable, show
    data freshness and uncertainty rather than silently presenting stale
    information as live.
8.  **Security and safety by design.** Minimise passenger data, enforce
    role-based access and never bypass airport security or approved
    baggage procedures.

------------------------------------------------------------------------

## 4. Product scope and boundaries

### 4.1 What BagFlow does

-   Ingests baggage, flight and operational handling events.
-   Normalises events from different source systems.
-   Maintains a time-ordered baggage journey.
-   Associates transfer bags with onward flights.
-   Calculates connection-risk scores.
-   Identifies missing, delayed, contradictory and stale events.
-   Opens and prioritises recovery cases.
-   Shows the last confirmed event and likely next operational handoff.
-   Recommends approved investigation and recovery steps.
-   Assigns work to authorised operational teams.
-   Tracks acknowledgement, progress, escalation and resolution.
-   Verifies outcomes against authoritative events.
-   Produces operational and historical performance analytics.

### 4.2 What BagFlow does not do

The first release will not:

-   Replace a Baggage Reconciliation System (BRS), Baggage Handling
    System (BHS), Departure Control System (DCS) or flight operations
    platform.
-   Control conveyor belts, sorters, aircraft loading equipment or
    airport security systems.
-   Independently authorise a bag to be loaded, unloaded, transferred or
    moved.
-   Override airline, airport, handler or aviation security procedures.
-   Guarantee that a bag will make a connection.
-   Treat a missing scan as proof of a missing bag.
-   Automatically change a passenger's itinerary or make compensation
    decisions.
-   Use facial recognition, passenger profiling or unrelated personal
    data.
-   Require a passenger-facing mobile application for its core value.

### 4.3 Product boundary

BagFlow is an operational intelligence and workflow layer. Source
systems remain authoritative for their own records and operational
controls.

------------------------------------------------------------------------

## 5. Users, roles and permissions

### Primary users

**Baggage Operations Controller** - Monitors transfer-bag risk across
flights. - Reviews the priority queue. - Assigns and escalates recovery
cases. - Monitors unresolved cases near departure deadlines.

**Transfer Baggage Agent** - Investigates the last confirmed location or
event. - Acknowledges assigned work. - Records findings and progress. -
Requests escalation where necessary.

**Ground-Handling Supervisor** - Views work assigned to their
organisation or operational area. - Allocates available staff through
approved local procedures. - Monitors overdue tasks and handoff
completion.

**Airline Station Operations Manager** - Reviews flight-level baggage
performance. - Monitors missed connections and recovery outcomes. -
Investigates recurring operational problems.

**Airport Operations Analyst** - Studies bottlenecks, event quality and
handoff performance. - Compares performance across flights, stations and
time periods.

**System Administrator / Integration Engineer** - Configures data
sources, mappings, permissions and service health. - Reviews failed
events and integration errors.

### Permission model

Use role-based access control (RBAC), scoped by organisation, station,
terminal, operational area and assigned responsibility.

  ---------------------------------------------------------------------------------------
  Capability             Controller          Agent   Supervisor      Analyst        Admin
  ----------------- --------------- -------------- ------------ ------------ ------------
  View permitted                Yes       Assigned   Team scope    Read-only          Yes
  cases                                                                      

  Create recovery               Yes   Configurable          Yes           No          Yes
  case                                                                       

  Assign/reassign               Yes             No   Team scope           No          Yes
  case                                                                       

  Update task                   Yes            Yes          Yes           No          Yes
  progress                                                                   

  Approve              According to   According to According to           No        No by
  consequential        local policy   local policy local policy                   default
  action                                                                     

  View analytics                Yes        Limited   Team scope          Yes          Yes

  Configure                      No             No           No           No          Yes
  integrations                                                               

  Review audit        Scope-limited      Own cases   Team scope    Read-only          Yes
  history                                                                    
  ---------------------------------------------------------------------------------------

Actual permissions and approval requirements must be configurable to
each operator's governance model.

------------------------------------------------------------------------

## 6. Core product workflow

BagFlow's main workflow is:

1.  **Ingest:** Receive authorised baggage, flight and operational
    events.
2.  **Normalise:** Convert source-specific records into a common event
    format.
3.  **Reconstruct:** Update the bag's journey and current connection
    context.
4.  **Evaluate:** Calculate risk using time remaining, event history,
    operational cut-offs and data confidence.
5.  **Create:** Open or update a recovery case when configured
    thresholds are met.
6.  **Prioritise:** Rank cases by urgency, consequence, confidence and
    recovery feasibility.
7.  **Coordinate:** Recommend next steps and assign work to an
    authorised team.
8.  **Execute:** Staff investigate and update case progress.
9.  **Verify:** Confirm loading or an alternative outcome from
    authoritative records.
10. **Learn:** Feed verified outcomes into performance reporting and
    model evaluation.

### 6.1 Illustrative operational scenario

All values below are synthetic and are not actual Heathrow or airline
operational data.

**Connecting flight:** BA 081\
**Time until scheduled departure:** 55 minutes\
**Transfer bags expected:** 184\
**Bags currently flagged at risk:** 12

BagFlow detects:

-   8 bags have no confirmed event showing arrival at the expected
    transfer sorting area.
-   4 bags have incomplete or inconsistent handling-event sequences.
-   The available connection window is shrinking.

BagFlow creates a recovery case for each affected bag, groups the cases
under the same flight disruption, and recommends:

1.  Investigate the 8 outstanding transfer-bag events through the
    authorised handling workflow.
2.  Assign the relevant transfer team to verify the bags' last confirmed
    handling events.
3.  Escalate the 4 incomplete records for source-system verification.
4.  Recalculate risk when new events, flight changes or task updates
    arrive.
5.  Verify the final outcome against loading or other authoritative
    operational records.

The dashboard must distinguish between: - **Confirmed:** Supported by an
authoritative source event. - **Inferred:** Estimated from available
events and operational context. - **Unknown:** Insufficient or
contradictory information.

A bag with no recent scan must not automatically be displayed as
physically missing.

------------------------------------------------------------------------

## 7. Functional requirements

### Module A --- Operational event ingestion

**Purpose:** Receive baggage and flight events from multiple systems.

Supported source categories:

-   Baggage information and messaging systems.
-   Baggage Reconciliation Systems.
-   Baggage Handling Systems.
-   Departure Control Systems.
-   Flight schedules and flight status providers.
-   Ground-handler task or operations systems.
-   Approved manual operational updates.

Initial prototype adapters: - Synthetic baggage event generator. -
CSV/JSON event import. - REST webhook endpoint. - Mock flight schedule
provider. - Mock ground-handler task provider.

Production integration candidates include standard baggage messaging and
existing supplier APIs. Integration formats and contractual access must
be confirmed with each operator.

**Requirements** - Accept events asynchronously. - Validate required
fields and source identity. - Preserve original source payloads in a
restricted raw-event store. - Normalise events into a canonical
schema. - Handle duplicate delivery idempotently. - Support delayed and
out-of-order events. - Quarantine invalid messages. - Track source
health and event freshness. - Retry transient failures without creating
duplicate operational actions.

### Module B --- Baggage journey reconstruction

**Purpose:** Maintain a coherent event history for each bag.

A bag journey should show: - Bag reference and tag identifier. -
Associated passenger journey reference, where permitted. - Origin and
destination. - Inbound and onward flight references. - Expected transfer
route. - Confirmed handling events. - Source and timestamp for each
event. - Event confidence and data-quality status. - Last confirmed
event. - Expected next event. - Current recovery status.

The journey is an event-derived operational view, not an assertion of
continuous physical location tracking.

### Module C --- Connection-risk engine

**Purpose:** Identify bags that may not complete their transfer before
the relevant operational cut-off.

Risk inputs may include: - Scheduled and estimated inbound arrival. -
Onward flight departure. - Applicable baggage acceptance/loading
cut-off. - Minimum connection time and relevant station-specific process
constraints. - Time since last confirmed event. - Expected versus
observed event sequence. - Historical processing-time distributions. -
Flight disruption indicators. - Data-source freshness and reliability. -
Whether a recovery task is already in progress.

**Risk output** - Risk score from 0 to 100. - Risk category: Low,
Elevated, High or Critical. - Estimated probability of missing the
onward flight, only when a calibrated model is available. - Predicted
time-to-next-milestone, where supported. - Primary contributing
factors. - Data confidence. - Recommended review deadline.

Do not confuse a risk score with a statistically calibrated probability.
The UI must label each correctly.

**Initial approach:** A transparent, configurable rules-based baseline.
Introduce a trained model only after collecting sufficient
representative, labelled historical data.

### Module D --- Recovery case management

**Purpose:** Turn a risk signal into an owned operational case.

Each case contains: - Unique case ID. - Bag reference. - Inbound and
onward flight. - Risk level and contributing factors. - Last confirmed
event. - Outstanding or inconsistent events. - Assigned organisation and
team. - Assigned operator, where appropriate. - Priority and review
deadline. - Recommended next action. - Case status. - Comments and
evidence references. - Complete audit history.

**Case statuses** - `OPEN` - `ACKNOWLEDGED` - `INVESTIGATING` -
`ACTION_REQUIRED` - `ESCALATED` - `AWAITING_VERIFICATION` -
`RECOVERED` - `MISSED_CONNECTION` - `CLOSED` - `CANCELLED`

A case should not be marked recovered simply because an operator clicks
a button. Where possible, require supporting evidence from an
authoritative source event.

### Module E --- Recovery recommendation engine

**Purpose:** Recommend safe, context-aware next steps.

Examples: - Verify the last confirmed transfer event. - Check the
relevant source system for delayed event delivery. - Request
investigation from the responsible transfer team. - Escalate an
unacknowledged task to the authorised supervisor. - Reassess the case
after an updated inbound arrival estimate. - Verify loading against the
onward flight's authoritative baggage record. - Initiate the operator's
approved alternative baggage recovery process if the connection is no
longer feasible.

Recommendations must be: - Linked to the reason for the alert. -
Relevant to the case's current state. - Limited to configured, approved
actions. - Traceable to their input evidence. - Reviewable by an
authorised person.

BagFlow must not invent physical locations or issue instructions that
bypass local operational procedures.

### Module F --- Task assignment and escalation

**Purpose:** Establish clear operational ownership.

Requirements: - Assign tasks to permitted teams. - Set acknowledgement
and completion deadlines. - Track task acceptance. - Support
reassignment with a reason. - Escalate overdue or unacknowledged
tasks. - Notify permitted users through configured channels. - Record
every transition. - Prevent unauthorised users from closing or approving
restricted tasks.

### Module G --- Flight connection overview

**Purpose:** Give controllers a flight-centred view of transfer risk.

Display: - Flight number and destination. - Scheduled and estimated
departure. - Relevant operational cut-off. - Expected transfer-bag
volume. - Bags with confirmed loading events. - Bags awaiting expected
events. - Bags at elevated risk. - Open and overdue recovery cases. -
Event-source freshness.

The dashboard should support drill-down from flight → recovery group →
bag → event timeline → assigned task.

### Module H --- Operational analytics

**Purpose:** Help managers understand where and why transfer recovery
fails.

Initial metrics: - Transfer bags processed. - Transfer connection
success rate. - Missed-connection rate. - Bags flagged at risk. - Risk
alert precision and recall, once outcomes are labelled. - Median time
from risk detection to acknowledgement. - Median time to case
resolution. - Percentage of cases acknowledged within target. - Recovery
rate among cases receiving intervention. - Missing-event frequency by
source. - Performance by station, flight, handler, process stage and
time period.

Analytics must avoid attributing fault to a team solely because the last
recorded scan came from that team. Event gaps and custody handoffs must
be interpreted carefully.

### Module I --- Audit and operational evidence

Record: - Original event reference. - Normalised event. - Source and
ingestion timestamp. - Model or rule version used for a risk
assessment. - Risk factors and score at decision time. - Recommendation
shown. - User who acknowledged or changed a case. - Assignment and
escalation history. - Evidence supporting final outcome.

Audit records should be append-only at the application level,
access-controlled and retained according to customer policy and
applicable requirements.

------------------------------------------------------------------------

## 8. AI and decision intelligence

AI should improve operational decisions, not serve as a marketing label.

### 8.1 Stage 1 --- Deterministic risk baseline

Start with explainable rules using: - Remaining time before the
applicable cut-off. - Expected handling milestones. - Observed event
sequence. - Time elapsed since the last confirmed event. - Flight delay
changes. - Station-specific process windows.

The output should include a reason list, not just a number.

Example: - Elevated risk because the inbound flight has arrived but the
expected transfer event is not yet recorded. - Confidence reduced
because the baggage event feed is delayed. - Recovery feasibility is
uncertain because the onward-flight cut-off is approaching.

### 8.2 Stage 2 --- Predictive modelling

Once sufficient historical data exists, train models to estimate: -
Probability of missing the onward flight. - Expected time to the next
handling milestone. - Likelihood that a case can still be recovered. -
Which cases are most likely to benefit from intervention.

Potential model approaches: - Gradient-boosted decision trees for
structured operational data. - Survival analysis for time-to-event
estimation. - Calibrated classification models for missed-connection
risk. - Anomaly detection for unusual event sequences and source
behaviour.

Model requirements: - Train/test separation by time and, where possible,
station. - Evaluation across different operational conditions. -
Probability calibration. - Drift monitoring. - Versioned features and
models. - Human-readable contributing factors. - Fallback to rules when
model confidence is inadequate.

Avoid training on synthetic data and presenting the resulting
performance as real-world predictive accuracy.

### 8.3 Stage 3 --- Recovery prioritisation

Prioritisation should account for more than risk probability.

A useful conceptual model:

`Priority = f(missed-connection risk, time remaining, consequence, recoverability, data confidence)`

The exact formula should be configurable and evaluated with operations
experts.

A highly risky bag that cannot realistically be recovered may require a
different workflow from a moderately risky bag that can still be located
and processed. The system should communicate this distinction rather
than simply sort by risk score.

### 8.4 Stage 4 --- Natural-language operational assistant

An optional assistant can answer questions using authorised BagFlow
records, for example: - Why is this bag flagged? - Which events have
been confirmed? - Which cases for this flight remain unacknowledged? -
What caused the risk score to change? - Which recovery cases are
awaiting verification?

The assistant must retrieve from structured operational records, cite
the underlying case or event references in the UI, respect permissions
and avoid inventing facts.

It must not independently approve operational actions.

------------------------------------------------------------------------

## 9. User experience and main screens

### Screen 1 --- Operations overview

A controller's landing page.

Key areas: - Current operational summary. - Flights with the highest
connection risk. - Critical and high-priority cases. - Cases awaiting
acknowledgement. - Overdue tasks. - Source-system health. - Recent
operational changes.

### Screen 2 --- Flight connection detail

A flight-centred workspace.

Sections: - Flight timeline and operational cut-off. - Transfer-bag
summary. - Risk distribution. - Bags requiring intervention. - Recovery
teams and open tasks. - Recent event updates.

### Screen 3 --- Recovery queue

A sortable, filterable queue.

Suggested columns: - Priority. - Bag reference. - Onward flight. - Time
to cut-off. - Risk category. - Last confirmed event. - Data
confidence. - Assigned team. - Case age. - Status.

Filters: - Station. - Terminal or operational area. - Flight. - Risk
level. - Assigned team. - Case status. - Time remaining.

### Screen 4 --- Bag journey

A chronological timeline of: - Expected events. - Confirmed events. -
Missing or delayed events. - Contradictory events. - Source-system
updates. - Risk-score changes.

Each event should show its source, event time, ingestion time and
confidence.

### Screen 5 --- Recovery case workspace

The main operational workspace.

Display: - Case summary. - Why it was flagged. - Last confirmed event. -
Outstanding evidence. - Recommended next steps. - Assigned team and task
deadline. - Comments and handoff history. - Verification status. - Audit
trail.

### Screen 6 --- Analytics

Charts and reports for: - Missed connections over time. - Risk alerts by
flight and station. - Recovery response times. - Event completeness. -
Operational bottlenecks. - Case outcomes. - Model performance.

### Screen 7 --- Integration and data health

For administrators and integration engineers: - Connected data
sources. - Last successful event. - Event throughput. - Failed and
quarantined messages. - Duplicate-event rate. - Schema validation
errors. - Consumer lag. - API health.

------------------------------------------------------------------------

## 10. System architecture

### 10.1 Architectural approach

Use a modular, event-driven backend with clear domain boundaries.

The system should be designed around the baggage event lifecycle rather
than a collection of unrelated CRUD endpoints.

### 10.2 Proposed technology stack

  ------------------------------------------------------------------------
  Layer                    Technology              Responsibility
  ------------------------ ----------------------- -----------------------
  Frontend                 Next.js + TypeScript    Operational dashboard
                                                   and case workspaces

  UI                       Tailwind CSS +          Consistent, accessible
                           component library       operations interface

  Backend API              Python + FastAPI        REST APIs,
                                                   authentication and
                                                   domain services

  Event streaming          Redpanda or Apache      Durable event
                           Kafka                   distribution

  Background processing    Python workers          Normalisation, risk
                                                   evaluation and workflow
                                                   processing

  Primary database         PostgreSQL              Operational records,
                                                   users, cases and
                                                   configuration

  Geospatial/time-series   Only if justified       Optional future
  extensions                                       operational analysis

  Cache                    Redis                   Short-lived cache, rate
                                                   limits and distributed
                                                   coordination

  Object storage           S3-compatible storage   Restricted raw event
                                                   payloads and exports

  ML                       scikit-learn / XGBoost  Risk models and
                                                   evaluation

  Model tracking           MLflow                  Model versions and
                                                   experiment tracking

  Observability            OpenTelemetry +         Metrics, traces and
                           Prometheus + Grafana    service health

  Deployment               Docker Compose          Reproducible local
                           initially               environment

  API documentation        OpenAPI                 Integration contracts
  ------------------------------------------------------------------------

**Recommendation:** Use a modular monolith for the initial application,
with separately deployed event consumers and workers. Do not begin with
a large microservices architecture. The event stream provides
asynchronous boundaries without introducing unnecessary service
complexity.

### 10.3 High-level architecture

``` text
 Baggage Systems     Flight Systems     Handler Systems
      |                   |                   |
      +-------------------+-------------------+
                          |
                  Integration Adapters
                          |
                   Event Ingestion API
                          |
                   Durable Event Broker
                          |
                Event Normalisation Layer
                          |
              Canonical Baggage Event Store
                          |
             +------------+-------------+
             |            |             |
       Journey Engine  Flight Context  Data Quality
             |            |             |
             +------------+-------------+
                          |
                  Connection Risk Engine
                          |
                 Recovery Case Engine
                          |
             Recommendation & Assignment
                          |
              Operational REST / WebSocket
                          |
                  BagFlow Dashboard
                          |
                Audit and Analytics
```

### 10.4 Important architectural decisions

**Event-driven processing:** Baggage and flight updates arrive
asynchronously. The system must not assume events are received in
chronological order.

**Idempotency:** Re-delivered events must not create duplicate journey
milestones, cases or tasks.

**Event time versus ingestion time:** Store both. A delayed message may
describe an event that happened several minutes earlier.

**Replayability:** Preserve enough event history to rebuild journey
projections and investigate processing defects.

**Source isolation:** Failure of one integration should not stop
unrelated sources or stations from processing events.

**Versioned contracts:** Source adapters and canonical event schemas
should be versioned.

**Transactional consistency:** Use database transactions and an outbox
pattern where a database change must reliably produce a downstream
event.

------------------------------------------------------------------------

## 11. Canonical data model

The following entities form the initial domain model.

### Core entities

**Organisation** - `id` - `name` - `organisation_type` - `status`

Types include airline, airport operator, ground handler and platform
administrator.

**Station** - `id` - `airport_code` - `name` - `timezone` - `status`

**Flight** - `id` - `flight_number` - `operating_carrier` -
`origin_station_id` - `destination_station_id` -
`scheduled_departure_at` - `estimated_departure_at` -
`actual_departure_at` - `flight_status`

**Bag** - `id` - `bag_tag_reference` - `journey_reference` -
`origin_station_id` - `final_destination` - `created_at`

Passenger identity should not be required for the core recovery
workflow. Where a passenger association is necessary, use a restricted,
pseudonymous reference.

**BagJourney** - `id` - `bag_id` - `inbound_flight_id` -
`outbound_flight_id` - `expected_transfer_station` - `journey_status`

**BaggageEvent** - `id` - `bag_id` - `source_system_id` -
`source_event_id` - `event_type` - `event_time` - `ingested_at` -
`location_reference` - `flight_reference` - `payload_reference` -
`confidence` - `schema_version`

**ConnectionAssessment** - `id` - `bag_journey_id` - `risk_score` -
`risk_category` - `estimated_miss_probability` - `data_confidence` -
`assessment_method` - `model_version` - `reason_codes` - `assessed_at`

`estimated_miss_probability` is nullable until a calibrated predictive
model is deployed.

**RecoveryCase** - `id` - `bag_journey_id` -
`connection_assessment_id` - `priority` - `status` -
`assigned_team_id` - `assigned_user_id` - `review_deadline_at` -
`opened_at` - `resolved_at` - `resolution_code`

**RecoveryTask** - `id` - `recovery_case_id` - `task_type` -
`assigned_team_id` - `assigned_user_id` - `status` - `due_at` -
`completed_at` - `completion_evidence_reference`

**AuditRecord** - `id` - `actor_type` - `actor_id` - `action` -
`entity_type` - `entity_id` - `before_state` - `after_state` -
`reason` - `created_at`

### Relationships

``` text
Organisation
  └── Users / Teams

Station
  └── Flights

Bag
  └── BagJourney
        ├── Inbound Flight
        ├── Outbound Flight
        ├── Baggage Events
        ├── Connection Assessments
        └── Recovery Case
              ├── Recovery Tasks
              ├── Comments / Evidence
              └── Audit Records
```

### Data modelling rules

-   Use UUIDs for internal identifiers.
-   Treat bag-tag references as sensitive operational identifiers.
-   Store timestamps in UTC and display them in station-local time.
-   Preserve source identifiers for traceability.
-   Do not overwrite source events to correct history; append
    corrections or superseding records.
-   Separate operational state from derived risk assessments.
-   Define retention and deletion policies with the customer.

------------------------------------------------------------------------

## 12. Canonical event model

A normalised event should be independent of the source system's original
message format.

Example:

``` json
{
  "event_id": "evt_01J_SYNTHETIC",
  "event_type": "BAG_TRANSFER_DELIVERED",
  "bag_reference": "BAG-SYN-000184",
  "flight_reference": "BA081",
  "station": "LHR",
  "event_time": "2026-12-22T18:41:00Z",
  "ingested_at": "2026-12-22T18:41:04Z",
  "source": {
    "system": "synthetic_brs",
    "event_id": "source-event-184"
  },
  "location_reference": "TRANSFER_AREA_A",
  "confidence": "SOURCE_CONFIRMED",
  "schema_version": "1.0"
}
```

Illustrative event types:

-   `BAG_ACCEPTED`
-   `BAG_LOADED`
-   `BAG_TRANSFER_DELIVERED`
-   `BAG_TRANSFER_RECEIVED`
-   `BAG_SORTED`
-   `BAG_SENT_TO_LOADING`
-   `BAG_LOADING_CONFIRMED`
-   `BAG_UNLOADED`
-   `FLIGHT_DELAY_UPDATED`
-   `FLIGHT_GATE_CHANGED`
-   `HANDLING_TASK_CREATED`
-   `HANDLING_TASK_ACKNOWLEDGED`
-   `HANDLING_TASK_COMPLETED`
-   `BAG_CONNECTION_MISSED`
-   `BAG_RECOVERY_CONFIRMED`

These are BagFlow's internal event names, not a claim that every source
system uses these exact message types. Each adapter maps its source
vocabulary to the canonical model.

------------------------------------------------------------------------

## 13. API design

Use versioned REST endpoints for operational commands and queries. Use
WebSockets or server-sent events for live dashboard updates.

### Ingestion

``` http
POST /api/v1/integrations/events
POST /api/v1/integrations/flight-updates
GET  /api/v1/integrations/sources
GET  /api/v1/integrations/sources/{source_id}/health
```

### Flights

``` http
GET /api/v1/flights
GET /api/v1/flights/{flight_id}
GET /api/v1/flights/{flight_id}/transfer-summary
GET /api/v1/flights/{flight_id}/recovery-cases
```

### Bags and journeys

``` http
GET /api/v1/bags/{bag_id}
GET /api/v1/bags/{bag_id}/journey
GET /api/v1/bags/{bag_id}/events
GET /api/v1/bag-journeys/{journey_id}/risk
```

### Recovery cases

``` http
GET  /api/v1/recovery-cases
POST /api/v1/recovery-cases
GET  /api/v1/recovery-cases/{case_id}
POST /api/v1/recovery-cases/{case_id}/acknowledge
POST /api/v1/recovery-cases/{case_id}/assign
POST /api/v1/recovery-cases/{case_id}/escalate
POST /api/v1/recovery-cases/{case_id}/resolve
POST /api/v1/recovery-cases/{case_id}/verify
```

### Tasks

``` http
GET  /api/v1/tasks
POST /api/v1/tasks
POST /api/v1/tasks/{task_id}/accept
POST /api/v1/tasks/{task_id}/complete
```

### Analytics

``` http
GET /api/v1/analytics/transfer-performance
GET /api/v1/analytics/recovery-performance
GET /api/v1/analytics/event-quality
GET /api/v1/analytics/risk-performance
```

### API requirements

-   Authentication and authorisation on every protected endpoint.
-   Tenant and organisation scoping.
-   Idempotency keys for retryable commands.
-   Pagination and filtering.
-   Consistent error envelopes.
-   Rate limits per integration.
-   Request correlation IDs.
-   Audit logging for state-changing operations.
-   Explicit distinction between source events and user commands.

------------------------------------------------------------------------

## 14. Security, privacy and safety

Aviation operations are sensitive. Security cannot be postponed until
deployment.

### Security requirements

-   Organisation-aware RBAC.
-   Strong authentication and optional enterprise SSO.
-   Encryption in transit and at rest.
-   Secrets stored outside source code.
-   Strict tenant isolation.
-   Input validation and schema enforcement.
-   Rate limiting and abuse protection.
-   Audit trails for privileged actions.
-   Restricted access to raw source payloads.
-   Backup and disaster-recovery procedures.
-   Dependency and container vulnerability scanning.
-   Security logging and incident response procedures.

### Privacy requirements

-   Collect only data needed for baggage recovery.
-   Prefer pseudonymous passenger journey references.
-   Avoid storing full passenger profiles.
-   Separate passenger-contact workflows from operational baggage
    records.
-   Define data retention and deletion policies.
-   Restrict passenger information to users with a legitimate
    operational need.
-   Support applicable privacy and data-protection obligations in
    deployment jurisdictions.

### Operational safety requirements

-   No direct control of physical baggage equipment.
-   No autonomous override of baggage reconciliation or security checks.
-   Recommendations must remain within approved local procedures.
-   Human approval for consequential operational actions.
-   Explicit data-staleness warnings.
-   Fail-safe behaviour when event feeds are unavailable.
-   Full traceability for model-driven recommendations.

BagFlow is decision support, not a safety-critical control system. Any
production deployment requires review by the airport, airline, ground
handler and their relevant safety, security, IT and compliance
functions.

------------------------------------------------------------------------

## 15. Competitive landscape and differentiation

BagFlow enters an established market. The product must be honest about
this.

### Relevant existing solutions

**SITA Bag Radar**\
Provides baggage analytics, disruption monitoring and AI-driven
predictive insights. It is a direct adjacent competitor and overlaps
with parts of BagFlow's prediction and visibility proposition.

**SITA Bag Manager**\
Provides baggage management and reconciliation capabilities.

**SITA Bag Journey**\
Provides a unified baggage journey view and tracking history.

**SITA WorldTracer / Auto Reflight**\
Supports baggage tracing and recovery workflows, including automated
reflighting capabilities.

Official product references: - [SITA Bag
Radar](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/bag-radar/) -
[SITA Bag
Manager](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-bag-manager/) -
[SITA Bag
Journey](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-bag-journey/) -
[SITA WorldTracer Auto
Reflight](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-worldtracer-auto-reflight)

### Proposed BagFlow differentiation

BagFlow should specialise in the operational workflow between a risk
alert and a verified outcome.

Its potential differentiators:

1.  **Connection-centric case management:** The primary unit of work is
    a threatened transfer connection, not a generic baggage analytics
    record.
2.  **Cross-organisation ownership:** Cases can be routed and tracked
    across permitted airline, airport and handler teams.
3.  **Recovery feasibility:** Prioritisation considers whether
    intervention is still practical, not just the likelihood of failure.
4.  **Evidence-aware operations:** Missing scans, delayed feeds and
    contradictory records are represented explicitly.
5.  **Configurable operational playbooks:** Each station can define
    approved task templates, escalation rules and deadlines.
6.  **Outcome-based analytics:** Measure whether interventions changed
    outcomes, while avoiding unsupported causal claims.

These are product hypotheses to validate with actual baggage operations
professionals. They are not claims that incumbent products cannot
perform these functions.

### Positioning statement

For airline and airport baggage operations teams that need to manage
threatened transfer connections, BagFlow is a recovery orchestration
platform that converts baggage and flight events into prioritised,
accountable recovery cases. Unlike a tracking-only view, BagFlow follows
the operational response through assignment, escalation and outcome
verification while integrating with existing systems.

------------------------------------------------------------------------

## 16. MVP definition

The MVP should demonstrate the complete recovery loop without requiring
access to a real airport's proprietary systems.

### MVP objective

Simulate a realistic transfer-baggage operation, detect bags at risk of
missing an onward flight, open recovery cases, coordinate tasks and
verify outcomes from incoming synthetic events.

### Must-have features

**Data** - Synthetic flight schedule generator. - Synthetic baggage
event generator. - Event ingestion API. - Canonical event
normalisation. - Duplicate and out-of-order event handling.

**Intelligence** - Bag journey reconstruction. - Rules-based
connection-risk engine. - Explainable risk reasons. - Data freshness and
confidence indicators. - Risk recalculation after relevant events.

**Workflow** - Recovery case creation. - Recovery queue. - Task
assignment. - Acknowledgement and escalation. - Case status
transitions. - Outcome verification.

**Interface** - Operations overview. - Flight connection detail. -
Recovery queue. - Bag journey timeline. - Recovery case workspace. -
Basic analytics. - Integration health screen.

**Engineering** - Authentication and RBAC. - Audit history. - Automated
tests. - Docker-based local environment. - API documentation. - Seed
data and repeatable demo scenarios.

### Explicitly out of MVP

-   Live airport or airline integrations.
-   Production ML model trained on real operational history.
-   Passenger mobile application.
-   Automated passenger notifications.
-   Direct integration with physical baggage equipment.
-   Automated baggage routing or loading decisions.
-   Multi-airport enterprise billing.
-   Complex interline settlement.

------------------------------------------------------------------------

## 17. Synthetic demonstration scenario

Build a repeatable simulation around one inbound flight and one onward
connection.

### Scenario configuration

  Field                                       Synthetic value
  ------------------------------------------- -----------------
  Station                                     LHR
  Onward flight                               BA 081
  Scheduled departure                         19:45 local
  Transfer bags                               184
  Bags with normal event progression          172
  Bags requiring review                       12
  Bags without expected transfer-area event   8
  Bags with incomplete event sequence         4
  Initial time to departure                   55 minutes

### Simulation sequence

1.  Generate inbound flight arrival and baggage acceptance context.
2.  Publish normal transfer events for 172 bags.
3.  Withhold the expected transfer-area event for 8 bags.
4.  Publish incomplete or contradictory event sequences for 4 bags.
5.  Trigger a risk assessment.
6.  Open and prioritise recovery cases.
7.  Assign tasks to synthetic transfer teams.
8.  Publish new events for some bags.
9.  Update task progress for others.
10. Simulate the onward flight loading cut-off.
11. Verify which bags received loading confirmation.
12. Mark remaining cases for the configured alternative recovery
    workflow.
13. Generate an after-action report.

The demonstration should show how case priority changes as time passes
and evidence arrives. It should also show how a delayed event can reduce
confidence without necessarily proving that a bag is physically delayed.

### Demo success criteria

-   All 184 synthetic bags can be accounted for in the scenario.
-   The 12 intended exceptions are detected under the configured rules.
-   Duplicate events do not create duplicate cases.
-   Out-of-order events do not corrupt the journey timeline.
-   A late event updates the bag's status and risk assessment.
-   Each case has a visible owner or an explicit unassigned state.
-   Every state change is auditable.
-   Final outcomes are based on configured verification evidence.

These are software acceptance criteria, not claims about real-world
recovery performance.

------------------------------------------------------------------------

## 18. Non-functional requirements

  -----------------------------------------------------------------------
  Area                                MVP target
  ----------------------------------- -----------------------------------
  API availability                    Local prototype target; production
                                      SLA to be agreed

  Event processing                    Asynchronous and horizontally
                                      scalable

  Idempotency                         Duplicate source events must not
                                      duplicate effects

  Event ordering                      Out-of-order events supported

  Observability                       Structured logs, metrics and trace
                                      correlation

  Security                            RBAC, tenant scoping and audit
                                      trail

  Data integrity                      Source event preserved; derived
                                      state rebuildable

  Performance                         Dashboard and API targets
                                      benchmarked under synthetic load

  Recovery                            Documented backup and restore
                                      process

  Maintainability                     Modular domain boundaries and
                                      automated tests
  -----------------------------------------------------------------------

Do not advertise production availability or latency guarantees until
they have been measured in a representative deployment.

------------------------------------------------------------------------

## 19. Testing strategy

### Unit tests

-   Event schema validation.
-   Event normalisation.
-   Risk calculations.
-   Risk reason generation.
-   Case status transitions.
-   Permission checks.
-   Idempotency-key handling.

### Integration tests

-   Event broker to consumer.
-   Consumer to journey projection.
-   Journey projection to risk engine.
-   Risk engine to recovery case creation.
-   Case assignment and notification.
-   Verification against authoritative loading events.

### Resilience tests

-   Duplicate messages.
-   Out-of-order events.
-   Delayed events.
-   Missing events.
-   Malformed payloads.
-   Source-system outage.
-   Broker restart.
-   Worker restart.
-   Database transaction failure.
-   Replayed event history.

### Security tests

-   Cross-tenant access attempts.
-   Role escalation attempts.
-   Unauthorised case assignment.
-   Invalid integration credentials.
-   Audit-log tampering attempts.
-   Sensitive data exposure in logs.

### Model evaluation (future)

-   Precision and recall.
-   False-positive rate.
-   False-negative rate.
-   Calibration error.
-   Performance by station and operational condition.
-   Drift and stability.
-   Intervention usefulness.

A false negative can mean a missed opportunity to intervene; a false
positive can create unnecessary operational workload. Both must be
measured.

------------------------------------------------------------------------

## 20. Delivery roadmap

### Phase 1 --- Domain foundation

-   Define canonical baggage and flight events.
-   Design database schema.
-   Build event ingestion.
-   Implement synthetic event generator.
-   Build journey reconstruction.
-   Add idempotency and replay support.

**Deliverable:** A reliable event-driven baggage journey backend.

### Phase 2 --- Connection intelligence

-   Implement flight connection context.
-   Define configurable operational cut-offs.
-   Build the rules-based risk engine.
-   Add risk reasons and confidence.
-   Recalculate risk on new events.

**Deliverable:** Explainable connection-risk detection.

### Phase 3 --- Recovery operations

-   Build recovery case lifecycle.
-   Implement queue and assignment.
-   Add task acknowledgement and escalation.
-   Add audit history.
-   Implement outcome verification.

**Deliverable:** Complete recovery workflow.

### Phase 4 --- Operations interface

-   Build overview dashboard.
-   Build flight detail.
-   Build bag timeline.
-   Build case workspace.
-   Add basic operational analytics.
-   Add integration health view.

**Deliverable:** Demonstrable end-to-end product.

### Phase 5 --- Intelligence and hardening

-   Generate larger synthetic datasets.
-   Benchmark event processing.
-   Add replay and resilience tests.
-   Evaluate risk-rule performance.
-   Prototype predictive modelling only if suitable labels exist.
-   Document deployment, security and limitations.

**Deliverable:** Portfolio-ready technical product with credible
engineering evidence.

### Phase 6 --- Validation and integration discovery

-   Interview baggage operations professionals.
-   Validate actual recovery workflows.
-   Identify available integration standards and vendors.
-   Confirm data-sharing permissions.
-   Review airport-specific operational procedures.
-   Refine product differentiation against incumbent systems.

**Deliverable:** A validated product direction and realistic integration
plan.

------------------------------------------------------------------------

## 21. Business model and target market

### Potential customers

-   Airlines operating connecting-flight networks.
-   Hub airports.
-   Ground-handling companies.
-   Baggage operations service providers.
-   Airport technology integrators.

### Potential commercial models

**Enterprise SaaS** - Annual platform subscription. - Pricing based on
station, operational scope or baggage volume.

**Station-based licensing** - Subscription per airport station or
terminal.

**Integration and implementation** - Paid integration projects. -
Configuration of operational playbooks. - Data mapping and deployment
support.

**Enterprise analytics** - Additional reporting and benchmarking
modules.

Pricing should not be invented before customer discovery. Procurement,
integration costs, data access and enterprise support will be material
considerations.

### Potential value metrics

-   Reduction in missed transfer-bag connections.
-   Reduction in time from risk detection to acknowledgement.
-   Reduction in unresolved cases at departure cut-off.
-   Improvement in event completeness.
-   Faster investigation and recovery.
-   Lower manual case-handling workload.

BagFlow should measure these outcomes in pilots. It must not claim
savings or reductions without a baseline and credible comparison.

------------------------------------------------------------------------

## 22. Product risks and mitigations

  -----------------------------------------------------------------------
  Risk                    Why it matters          Mitigation
  ----------------------- ----------------------- -----------------------
  Poor event quality      Predictions become      Data-quality scoring
                          unreliable              and source health

  Delayed messages        Stale information may   Separate event time and
                          mislead operators       ingestion time

  False alerts            Staff may ignore the    Tune thresholds and
                          queue                   measure precision

  Missed alerts           Recoverable bags may be Measure recall and
                          overlooked              preserve human
                                                  oversight

  Fragmented ownership    Tasks may remain        Explicit ownership and
                          unassigned              escalation

  Incumbent competition   Existing vendors        Focus on workflow depth
                          already offer tracking  and validate
                          and analytics           differentiation

  Integration complexity  Airport systems are     Adapter architecture
                          heterogeneous           and phased integrations

  Sensitive operational   Exposure can create     Least privilege,
  data                    serious consequences    encryption and
                                                  auditability

  Over-automation         Incorrect actions may   Human authorisation and
                          disrupt operations      approved playbooks

  Synthetic-data bias     Prototype performance   Clearly label
                          may not generalise      simulations and seek
                                                  real-world validation
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 23. Success metrics

### Product adoption

-   Weekly active operational users.
-   Percentage of eligible cases handled through BagFlow.
-   Task acknowledgement rate.
-   Case completion rate.
-   User-reported usefulness of recommendations.

### Operational performance

-   Transfer-bag connection success rate.
-   Missed connection rate.
-   Time from first risk signal to case creation.
-   Time from case creation to acknowledgement.
-   Time to verified resolution.
-   Percentage of cases unresolved at cut-off.

### Data quality

-   Event completeness.
-   Duplicate event rate.
-   Delayed event rate.
-   Source availability.
-   Percentage of cases with sufficient evidence for verification.

### Intelligence quality

-   Alert precision and recall.
-   Risk probability calibration.
-   False-positive workload.
-   False-negative rate.
-   Performance by station and operating condition.

The primary outcome metric should be **the rate of transfer bags that
miss their onward flight**, interpreted alongside the operational
conditions and data coverage. Alert volume alone is not a measure of
success.

------------------------------------------------------------------------

## 24. Portfolio presentation

BagFlow should be presented as a serious aviation operations engineering
project, not an AI demo.

### What the project demonstrates

**Backend engineering** - Event-driven architecture. - Asynchronous
processing. - Idempotent consumers. - Event replay. - Data modelling. -
API design. - Workflow state machines.

**AI and data engineering** - Predictive risk modelling. - Time-to-event
analysis. - Feature engineering. - Model calibration. - Explainable
predictions. - Data-quality assessment.

**Distributed systems** - Message brokers. - Eventual consistency. -
Retry and dead-letter handling. - Failure isolation. - Observability.

**Product engineering** - Operational dashboards. - Role-based
workflows. - Multi-organisation access. - Auditability. -
Human-in-the-loop decision support.

### Recommended portfolio deliverables

1.  Working web application.
2.  Backend API with OpenAPI documentation.
3.  Architecture diagram.
4.  Event schema documentation.
5.  Synthetic event generator.
6.  Reproducible demo scenario.
7.  Automated test suite.
8.  Risk-engine technical note.
9.  Data model diagram.
10. Short product walkthrough video.
11. Engineering decision records.
12. Clear statement of what is simulated versus integrated.

### Suggested repository structure

``` text
bagflow/
├── apps/
│   ├── api/
│   └── web/
├── services/
│   ├── event-ingestion/
│   ├── journey-engine/
│   ├── risk-engine/
│   └── recovery-worker/
├── packages/
│   ├── contracts/
│   └── shared/
├── simulation/
│   ├── generators/
│   ├── scenarios/
│   └── fixtures/
├── infrastructure/
│   ├── docker/
│   └── observability/
├── docs/
│   ├── architecture.md
│   ├── event-model.md
│   ├── api.md
│   ├── security.md
│   └── decisions/
├── tests/
├── docker-compose.yml
└── README.md
```

------------------------------------------------------------------------

## 25. Final product verdict

**BagFlow is worth building, provided the scope remains focused on
baggage connection recovery rather than trying to recreate an entire
airport baggage management suite.**

Its strongest technical and product story is the complete operational
loop:

**Baggage event → connection-risk assessment → recovery case → team
assignment → operational action → outcome verification → performance
intelligence.**

The most important design decision is to make the recovery case the
centre of the product. The risk engine creates urgency, but the workflow
engine creates operational value.

The first version should use synthetic data, a rules-based risk engine
and a complete human-operated recovery workflow. Predictive ML and real
airport integrations should follow only when the data and validation
requirements are understood.

### Final positioning

> **BagFlow is an AI-powered baggage connection recovery platform that
> helps airlines, airports and ground handlers detect threatened
> transfer connections, coordinate recovery operations and verify
> outcomes through one accountable operational workflow.**

Build it as a modular, event-driven FastAPI platform with a TypeScript
operations dashboard. Make the event pipeline reliable, the risk
reasoning explainable and the recovery workflow convincing. Those
qualities will make this a much stronger portfolio project than adding
AI features before the operational foundation exists.

------------------------------------------------------------------------

## 26. Research references

1.  [IATA --- Baggage Tracking and Resolution
    753](https://www.iata.org/en/programs/ops-infra/baggage/baggage-tracking)
2.  [UK Civil Aviation Authority --- Heathrow Airport response to draft
    methodology (December
    2024)](https://www.caa.co.uk/media/dcfg54gq/heathrow-airport-ltd-response-caa-h8-draft-methodology_december-2024.pdf)
3.  [SITA --- Bag
    Radar](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/bag-radar/)
4.  [SITA --- Bag
    Manager](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-bag-manager/)
5.  [SITA --- Bag
    Journey](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-bag-journey/)
6.  [SITA --- WorldTracer Auto
    Reflight](https://www.sita.aero/solutions/sita-at-airports/sita-baggage-management/sita-worldtracer-auto-reflight)

*Research note: Product capabilities and vendor positioning can change.
Validate current integration specifications, standards, contracts and
operational procedures before any real-world deployment.*
