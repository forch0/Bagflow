// View types matching the live API shapes (verified against /openapi.json
// and live responses — the generated api-types.ts stays the path reference).

export interface Page<T> {
  items: T[];
  next_cursor?: string | null;
}

export interface CaseRow {
  id: string;
  case_number: string;
  bag_journey_id: string;
  bag_id: string;
  bag_tag_reference: string | null;
  priority: string | null;
  status: string;
  assigned_team_id: string | null;
  assigned_user_id: string | null;
  review_deadline_at: string | null;
  opened_at: string;
  transfer_station_id: string;
  outbound_flight_id: string | null;
  journey_status: string | null;
  risk_category: string | null;
  risk_score: number | null;
  data_confidence: string | null;
}

export interface Factor {
  code: string;
  detail: string;
  weight: number;
  evidence?: Record<string, unknown>;
}

export interface NextStep {
  code: string;
  label: string;
  required_role?: string;
  evidence_refs?: string[];
  action_endpoint?: string;
}

export interface TaskItem {
  id: string;
  recovery_case_id: string;
  task_type: string;
  status: string;
  assigned_team_id: string | null;
  assigned_user_id: string | null;
  acknowledge_by_at: string | null;
  due_at: string | null;
  completed_at: string | null;
  completion_note: string | null;
  created_at: string;
}

export interface CaseComment {
  id: string;
  author_user_id: string;
  body: string;
  created_at: string;
}

export interface CaseEvent {
  id: string;
  event_kind: string;
  actor_type: string;
  actor_id: string;
  detail: Record<string, unknown> | null;
  created_at: string;
}

export interface JourneyRef {
  id: string;
  status: string;
  data_quality: string;
  quality_flags: string[];
  bag_id?: string;
  bag_tag_reference?: string | null;
}

export interface Assessment {
  risk_score: number;
  risk_category: string;
  data_confidence: string;
  contributing_factors: Factor[];
  assessed_at: string;
}

export interface CaseDetail {
  id: string;
  case_number: string;
  bag_journey_id: string;
  connection_assessment_id: string | null;
  priority: string | null;
  status: string;
  assigned_team_id: string | null;
  assigned_user_id: string | null;
  review_deadline_at: string | null;
  opened_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  journey: JourneyRef;
  latest_assessment: Assessment | null;
  recommended_next_steps: NextStep[];
  tasks: TaskItem[];
  comments: CaseComment[];
  verification_event_id: string | null;
  resolution_code: string | null;
}

export interface Milestone {
  type: string;
  status: string; // EXPECTED | CONFIRMED | OVERDUE | MISSING | SUPERSEDED
  due_at: string | null;
  event_id: string | null;
  event_time: string | null;
  minutes_overdue?: number;
}

export interface CanonicalEvent {
  id: string;
  event_type: string;
  bag_reference: string;
  event_time: string;
  ingested_at: string;
  location_reference: string | null;
  flight_reference: string | null;
  confidence: string;
  is_correction: boolean;
  supersedes_event_id: string | null;
  source_event_id: string | null;
  schema_version: string;
  attributes: Record<string, unknown>;
}

export interface FlightRef {
  id: string;
  flight_number: string;
  status?: string;
  flight_status?: string;
  scheduled_departure_at: string | null;
  estimated_departure_at?: string | null;
  actual_departure_at?: string | null;
  scheduled_arrival_at?: string | null;
  estimated_arrival_at?: string | null;
  actual_arrival_at?: string | null;
  baggage_cutoff_at: string | null;
}

export interface Journey {
  journey_id: string;
  bag_id: string;
  bag_tag_reference: string;
  status: string;
  data_quality: string;
  quality_flags: string[];
  inbound_flight: FlightRef | null;
  outbound_flight: FlightRef | null;
  last_confirmed_event: CanonicalEvent | null;
  expected_next_event: string | null;
  milestones: Milestone[];
}

export interface FlightRow {
  id: string;
  flight_number: string;
  operating_carrier: string;
  origin_station_id: string;
  destination_station_id: string;
  scheduled_departure_at: string | null;
  estimated_departure_at: string | null;
  actual_departure_at: string | null;
  scheduled_arrival_at: string | null;
  estimated_arrival_at: string | null;
  actual_arrival_at: string | null;
  flight_status: string;
  baggage_cutoff_at: string | null;
}

export interface SourceFreshness {
  source: string;
  last_event_at: string | null;
  age_seconds: number | null;
  health: string;
}

export interface TransferSummary {
  flight_id: string;
  flight_number: string;
  flight_status: string;
  baggage_cutoff_at: string | null;
  expected_bags: number;
  confirmed_loaded: number;
  awaiting: number;
  at_risk: number;
  journey_status_breakdown: Record<string, number>;
  risk_breakdown: Record<string, number>;
  open_cases: number;
  source_freshness: SourceFreshness[];
}
