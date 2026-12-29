export type Gym = {
  id: number;
  name: string;
  timezone: string;
  call_start_hour: number;
  call_end_hour: number;
  allowed_weekdays: number[];
  days_before_expiry: number;
  days_after_expiry: number;
  min_gap_hours: number;
  max_attempts: number;
  max_callbacks: number;
  max_concurrent_calls: number;
  platform_max_concurrent_calls: number;
};

export type Me = { user: { id: string; email: string }; gym: Gym | null; role: string | null; dry_run: boolean };

export type Member = {
  id: number;
  name: string;
  phone: string;
  plan_id: number;
  plan: string; // for someone new: the plan to offer them first
  expiry_date: string; // for someone new: the day they asked about joining
  visits_last_30_days: number;
  language: string;
  status: "new" | "active" | "left";
  consent_voice: boolean;
  consent_whatsapp: boolean;
  opted_out: boolean;
  on_hold: string | null;
  settled: string | null;
  taken_care_of?: boolean; // only in the list: called lately, or a call is waiting
};

export type Contact = {
  id: string;
  member_id: number;
  member_name?: string;
  channel: "voice" | "whatsapp";
  purpose: string;
  status: string;
  note: string | null;
  created_at: string;
  sent_at: string | null;
  not_before: string | null;
  reason: string | null;
  outcome: string | null;
  transcript: string | null;
  tries?: number; // only on a campaign's page: calls this person has had from it
};

export type Plan = {
  id: number;
  name: string;
  price: number;
  duration_days: number;
  off_peak: boolean;
  max_discount_pct: number;
  description: string;
};

export type Decision = { allowed: boolean; code: string; wait: boolean };

export type Campaign = {
  id: string;
  name: string;
  channel: string;
  created_at: string;
  ends_at: string;
  total: number;
  queued: number;
  live?: number;
  completed: number;
  said_yes: number;
};

export type CampaignPreview = {
  campaign_id: string | null;
  preview: boolean;
  contacting: { member_id: number; name: string; channel: string; waiting_for: string | null }[];
  blocked: { member_id: number; name: string; why: string }[];
};

export type CampaignDetail = {
  name: string;
  channel: string;
  created_at: string;
  ends_at: string;
  status: Record<string, number>;
  outcomes: Record<string, number>;
  contacts: Contact[];
};

export type Stats = {
  members: number;
  new_people?: number;
  queued: number;
  calls_made: number;
  calls_answered: number;
  messages_sent: number;
  said_yes: number;
  renewed: number;
  joined?: number;
  awaiting_payment: number;
  on_hold: number;
  opted_out: number;
};

export type Attention = {
  on_hold: Member[];
  awaiting_payment: {
    offer_id: string;
    member_id: number;
    member_name: string;
    offer: string;
    amount: number;
    accepted_at: string;
  }[];
  recent_messages: { channel: string; member_id: number | null; text: string; at: string }[];
};
