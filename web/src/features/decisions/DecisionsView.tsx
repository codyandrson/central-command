import { useState, useEffect, useCallback, useRef } from 'react';
import {
  Check, X, Inbox, RefreshCw, ShieldAlert, RotateCcw,
  FileText, Mail, ChevronDown, CircleCheck, CircleAlert,
  Compass, MessageCircleQuestion, OctagonPause, ArrowRight, Hourglass, Ban,
  History, ExternalLink,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { retryResultText } from '@/features/outages/useOutages';
import { SpeakButton } from '@/features/tts/SpeakButton';
import { GoalPreviewCard } from '@/features/loe/GoalPreviewCard';
import type { GoalPreviewData } from '@/features/loe/extractGoalPreviews';
import { useDecisions } from './useDecisions';
import { BulkDismissDialog } from './BulkDismissDialog';
import { agingLevel, ageOf, oldestAge, STALE_HOURS, type OldestAge } from './aging';
import { ListDetailSplit } from '@/components/Splitter';
import type {
  AuditRecord, ChainLink, DecidedBy, DecisionSelection, GraphKnown, GraphKnownEpisode, JiraIssueSnapshot, OperatorItem, ProposalAction, ProposalDetail, ProposalSummary, ShadowMark, WaitingFacts, WorkItem,
} from './types';

/* The panes used to call `useDecisions()` themselves, which meant three live
   copies of the hook — three 30s polls, three push subscriptions, three full
   decisions.list fetches per event — so every action competed with the other
   two for the same Pi. There is ONE hook, in DecisionsView, and the panes take
   what they need as props. */
type Actions = ReturnType<typeof useDecisions>;

/** Bare address from a From header like `"Name" <a@b.com>` — the bulk-dismiss
 *  query needs the address alone, never the display name. */
function senderEmail(from?: string | null): string {
  if (!from) return '';
  const m = from.match(/<([^>]+)>/);
  return (m ? m[1] : from).trim();
}

/* ── Relative timestamp (same pattern as the kanban ProposalInbox) ── */
function RelativeTime({ iso }: { iso?: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(id);
  }, []);
  if (!iso) return null;
  const secs = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000));
  let label: string;
  if (secs < 60) label = 'just now';
  else if (secs < 3600) label = `${Math.floor(secs / 60)}m ago`;
  else if (secs < 86400) label = `${Math.floor(secs / 3600)}h ago`;
  else label = `${Math.floor(secs / 86400)}d ago`;
  return <span className="text-[0.667rem] text-muted-foreground tabular-nums">{label}</span>;
}

/* ── Aging (badge tier) ──
   The queue is oldest-first, so the oldest item is already at the top — what
   was invisible is HOW old, because every row's timestamp is the same muted
   grey. Same visual language as `session-stall-chip`: an amber pill that says
   how long, sitting inline so nothing the operator is reading moves. */
/** How long a dismissal has waited on the operator: from the moment it was
 *  PARKED, not from its enrolment. The backlog enrols in one batch, so by
 *  `enrolled_at` an item parked minutes ago read "8d" and the section label
 *  sat red for good; the mail's own date (`received_at`) is older still and is
 *  shown beside it as context. Older backends send no `parked_at`. */
function waitingSince(d: { parked_at?: string | null; enrolled_at?: string }): string | undefined {
  return d.parked_at ?? d.enrolled_at;
}

/** "mail from 30 Sep 2025" — the source's date, as context next to the wait. */
function MailDate({ iso }: { iso?: string | null }) {
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  const label = at.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  return (
    <span className="shrink-0 text-[0.667rem] text-muted-foreground" title={`The mail itself is dated ${at.toLocaleString()}`}>
      mail from {label}
    </span>
  );
}

function AgeChip({ iso }: { iso?: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(id);
  }, []);
  const level = agingLevel(iso, now);
  if (level === 'fresh') return null;
  const label = ageOf(iso, now);
  if (!label) return null;
  const stale = level === 'stale';
  return (
    <span
      data-testid="decision-age-chip"
      data-level={level}
      title={stale
        ? `Waiting ${label} — well past the ${STALE_HOURS}h mark. Whoever raised this is still blocked.`
        : `Waiting ${label}.`}
      className={`shrink-0 rounded-sm px-1.5 py-0.5 text-[0.6rem] font-bold ${
        stale ? 'bg-destructive/20 text-destructive' : 'bg-orange/20 text-orange'
      }`}
    >
      {label}
    </span>
  );
}

function SectionLabel({ children, count, oldest }: {
  children: React.ReactNode; count: number; oldest?: OldestAge | null;
}) {
  return (
    <div className="flex items-center gap-2 px-4 pt-4 pb-1.5 text-[0.667rem] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
      {children}
      <span className="rounded-full bg-muted px-1.5 py-0.5 tabular-nums">{count}</span>
      {/* Named only when the section actually has something old in it: a label
          that always carries an age becomes decoration and stops being read. */}
      {oldest && (
        <span
          data-testid="decision-section-oldest"
          className={`normal-case tracking-normal ${
            oldest.level === 'stale' ? 'text-destructive' : 'text-orange'
          }`}
        >
          oldest: {oldest.label}
        </span>
      )}
    </div>
  );
}

function AuditChip({ item }: { item: WorkItem }) {
  const audit = item.payload?.audit;
  if (!audit) return null;
  const concur = audit.verdict === 'concur';
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[0.6rem] font-semibold ${
        concur ? 'border-green/30 bg-green/8 text-green' : 'border-destructive/30 bg-destructive/8 text-destructive'
      }`}
      title={audit.rationale || ''}
    >
      {concur ? <CircleCheck size={9} /> : <CircleAlert size={9} />}
      auditor {audit.verdict}s
    </span>
  );
}

/* ── Consult provenance ──
   Drafter ≠ asker: a consulted specialist drafts the gated change itself, so
   the row's agent_id is the DRAFTER and `origin.consulted_by` is who asked.
   Without this the operator reads a Jira proposal from jira-expert with no clue
   it came out of triage's question. */
function OriginChip({ p }: { p: Pick<ProposalSummary, 'agent_id' | 'origin'> }) {
  const asker = p.origin?.consulted_by;
  if (!asker) return null;
  return (
    <span
      data-testid="proposal-origin-chip"
      className="cockpit-badge"
      title={`${p.agent_id} drafted this while being consulted by ${asker}. A rejection coaches ${p.agent_id}, the agent that owns these conventions.`}
    >
      drafted by {p.agent_id} · asked by {asker}
    </span>
  );
}

/* ── Redraft chain ──
   A redraft is a fresh proposal linked to the one it replaces. The server sends
   the link, the chain behind it and the limit; the cockpit words them. */
type RedraftFacts = Pick<ProposalSummary, 'redraft' | 'chain' | 'redraft_limit'>;

function redraftChipText(p: RedraftFacts): string | null {
  const r = p.redraft;
  if (!r) return null;
  if (r.cause === 'rejected') return 'redraft after your rejection';
  if (r.cause === 'failed') return 'redraft after a failed execution';
  const parent = p.chain?.[p.chain.length - 1];
  const moved = parent?.failure?.world_moved?.what_moved;
  const of = p.redraft_limit !== undefined ? `${r.world_moved_count} of ${p.redraft_limit}` : `${r.world_moved_count}`;
  return `redraft of ${r.of} · the world moved${moved ? `: ${moved}` : ''} · ${of}`;
}

function RedraftChip({ p }: { p: RedraftFacts }) {
  const text = redraftChipText(p);
  if (!text) return null;
  return (
    <span
      data-testid="redraft-chip"
      data-cause={p.redraft?.cause}
      className="cockpit-badge"
      title="This proposal replaces an earlier one. The earlier ones are listed in the detail pane."
    >
      {text}
    </span>
  );
}

/** FAILED at the end of a chain that hit the limit: the drafter was not
 *  resumed again. */
function ChainExhaustedMark({ p }: { p: Pick<ProposalSummary, 'status' | 'chain_exhausted'> }) {
  if (p.status !== 'FAILED' || !p.chain_exhausted) return null;
  return (
    <span
      data-testid="redraft-limit-reached"
      className="text-[0.667rem] font-semibold text-destructive"
      title="The world moved again on the last allowed redraft. The drafter was not resumed."
    >
      redraft limit reached
    </span>
  );
}

function chainLinkText(l: ChainLink): string {
  const who = l.approver ? ` by ${l.approver}` : '';
  const verdict = l.verdict ? `${l.verdict}${who}` : l.status.toLowerCase();
  const moved = l.failure?.world_moved?.what_moved;
  return `${verdict} · ${l.status}${moved ? ` · the world moved: ${moved}` : l.failure?.error ? ` · ${l.failure.error}` : ''}`;
}

function RedraftChain({ chain }: { chain?: ChainLink[] }) {
  if (!chain?.length) return null;
  return (
    <div data-testid="redraft-chain">
      <DetailHeading>Redraft chain</DetailHeading>
      <ol className="space-y-1">
        {chain.map((l, i) => (
          <li key={l.id} data-testid="chain-link" className="text-[0.733rem] text-foreground/85">
            <span className="text-muted-foreground">{i === 0 ? 'first draft' : `redraft ${i}`} · </span>
            <span className="font-mono text-[0.667rem]">{l.id}</span>
            {' — '}
            {chainLinkText(l)}
            {l.decided_at && <> · <RelativeTime iso={l.decided_at} /></>}
          </li>
        ))}
      </ol>
    </div>
  );
}

/* ── Which gate decided ── */
function decidedByText(d: DecidedBy): string {
  if (d.kind === 'auditor') return 'decided by the auditor';
  if (d.kind === 'operator') return 'decided by you';
  return `decided by ${d.overrides
    .map((o) => `override ${o.override_id}${o.scope_text ? ` (${o.scope_text})` : ''}`)
    .join(' and ')}`;
}

function DecidedByLabel({ decidedBy }: { decidedBy?: DecidedBy | null }) {
  if (!decidedBy) return null;
  return (
    <span
      data-testid="decided-by"
      data-kind={decidedBy.kind}
      className="text-[0.667rem] text-muted-foreground"
    >
      {decidedByText(decidedBy)}
    </span>
  );
}

function ShadowBadges({ shadow }: { shadow?: ShadowMark[] }) {
  if (!shadow?.length) return null;
  return (
    <>
      {shadow.map((m) => (
        <span
          key={m.override_id}
          data-testid="shadow-badge"
          title="This write would run by an override but is still in its shadow period: you decide it, and your approvals count toward the override going live."
          className="cockpit-badge"
        >
          shadow {m.k} of {m.n} of override {m.override_id}
        </span>
      ))}
    </>
  );
}

/* ── List rows ── */
function ProposalRowItem({ p, active, onSelect }: {
  p: ProposalSummary; active: boolean; onSelect: () => void;
}) {
  return (
    <button
      onClick={onSelect}
      data-active={active}
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left transition-colors last:border-b-0 hover:bg-primary/[0.04] data-[active=true]:bg-primary/[0.08]"
    >
      <FileText size={13} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{p.intent || '(no intent)'}</p>
        <p className="mt-0.5 truncate text-[0.667rem] text-muted-foreground">
          {p.origin?.consulted_by ? `${p.agent_id} · asked by ${p.origin.consulted_by}` : p.agent_id}
        </p>
        {!!p.shadow?.length && (
          <div className="mt-0.5 flex flex-wrap items-center gap-1"><ShadowBadges shadow={p.shadow} /></div>
        )}
        {p.redraft && <div className="mt-0.5 flex flex-wrap items-center gap-1"><RedraftChip p={p} /></div>}
      </div>
      <AgeChip iso={p.created_at} />
      <RelativeTime iso={p.created_at} />
    </button>
  );
}

/* ── Waiting (approved, the world is down) ── */

/** One short local time, the way the rest of this view prints an instant. */
function waitStamp(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString([], {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

/**
 * What an APPROVED proposal waiting on an outage is doing, in one sentence.
 * Three states, picked from the server's `waiting` facts (the cockpit derives
 * nothing — it renders them):
 *   - interrupted by a restart: nothing retries it, the operator moves it;
 *   - failing despite a healthy dependency: the loud rule's report;
 *   - waiting on the dependency, with how long it has been down and when the
 *     next retry is due.
 */
function waitingSentence(w: WaitingFacts): string {
  const deps = w.dependencies.join(', ');
  if (w.interrupted) return 'interrupted by a restart; retry or dismiss';
  if (w.failing_despite_probe) {
    return `failing despite a healthy ${deps}${w.last_error ? `: ${w.last_error}` : ''}`;
  }
  const down = w.down_since ? ` (down since ${waitStamp(w.down_since)})` : '';
  const retry = w.next_retry ? `, retry ${w.attempts + 1} at ${waitStamp(w.next_retry)}` : '';
  return `approved — waiting on ${deps}${down}${retry}`;
}

function WaitingRowItem({ p, active, onSelect }: {
  p: ProposalSummary; active: boolean; onSelect: () => void;
}) {
  return (
    <button
      onClick={onSelect}
      data-active={active}
      data-testid="waiting-row"
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left transition-colors last:border-b-0 hover:bg-primary/[0.04] data-[active=true]:bg-primary/[0.08]"
    >
      <Hourglass size={13} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{p.intent || '(no intent)'}</p>
        <p className="mt-0.5 text-[0.667rem] text-muted-foreground">{p.agent_id}</p>
        {p.redraft && <div className="mt-0.5 flex flex-wrap items-center gap-1"><RedraftChip p={p} /></div>}
        {p.waiting && (
          <p className="mt-0.5 text-[0.667rem] text-muted-foreground" data-testid="waiting-state">
            {waitingSentence(p.waiting)}
          </p>
        )}
      </div>
      <RelativeTime iso={p.created_at} />
    </button>
  );
}

/* ── History (decisions.history) ── */
const STATUS_BADGE_CLASS: Record<string, string> = {
  EXECUTED: 'border-green/30 bg-green/8 text-green',
  APPROVED: 'border-green/30 bg-green/8 text-green',
  REJECTED: 'border-destructive/22 bg-destructive/8 text-destructive',
  FAILED: 'border-destructive/22 bg-destructive/8 text-destructive',
  WITHDRAWN: 'border-border/40 bg-muted/40 text-muted-foreground',
  EXECUTING: 'border-primary/30 bg-primary/8 text-primary',
};

function StatusBadge({ status }: { status: string }) {
  const cls = STATUS_BADGE_CLASS[status] ?? 'border-border/40 bg-muted/40 text-muted-foreground';
  return (
    <span className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[0.6rem] font-semibold ${cls}`}>
      {status}
    </span>
  );
}

/** An EXECUTED proposal that ran under the retired dry-run mode — the world
 *  never changed. History: nothing executes that way any more. */
function SimulatedBadge() {
  return (
    <span
      data-testid="simulated-badge"
      title="Executed under the retired dry-run mode: this action was simulated, nothing was written."
      className="inline-flex items-center rounded-full border border-orange/30 bg-orange/10 px-1.5 py-0.5 text-[0.6rem] font-semibold text-orange"
    >
      SIMULATED
    </span>
  );
}

/** A decided proposal — read-only, no approve/reject/dismiss affordance. */
function HistoryRowItem({ p, active, onSelect }: {
  p: ProposalSummary; active: boolean; onSelect: () => void;
}) {
  return (
    <button
      onClick={onSelect}
      data-active={active}
      data-testid="history-row"
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left transition-colors last:border-b-0 hover:bg-primary/[0.04] data-[active=true]:bg-primary/[0.08]"
    >
      <FileText size={13} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{p.intent || '(no intent)'}</p>
        <div className="mt-0.5 flex items-center gap-1.5">
          <span className="truncate text-[0.667rem] text-muted-foreground">{p.agent_id}</span>
          <StatusBadge status={p.status} />
          {p.simulated && <SimulatedBadge />}
        </div>
        <DecidedByLabel decidedBy={p.decided_by} />
        {(p.redraft || p.chain_exhausted) && (
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
            <RedraftChip p={p} />
            <ChainExhaustedMark p={p} />
          </div>
        )}
      </div>
      <RelativeTime iso={p.decided_at} />
    </button>
  );
}

/** A confirmed dismissal (PROCESSED work item) — read-only, subject/source/when. */
function ProcessedRowItem({ item }: { item: WorkItem }) {
  return (
    <div
      data-testid="processed-row"
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left last:border-b-0"
    >
      <Mail size={13} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{item.subject || '(no subject)'}</p>
        <span className="truncate text-[0.667rem] text-muted-foreground">{item.source}</span>
      </div>
      <RelativeTime iso={item.terminal_at} />
    </div>
  );
}

function DismissalRowItem({ d, active, onSelect }: {
  d: WorkItem; active: boolean; onSelect: () => void;
}) {
  return (
    <button
      onClick={onSelect}
      data-active={active}
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left transition-colors last:border-b-0 hover:bg-primary/[0.04] data-[active=true]:bg-primary/[0.08]"
    >
      <Mail size={13} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{d.subject || '(no subject)'}</p>
        <div className="mt-0.5 flex items-center gap-1.5">
          <span className="truncate text-[0.667rem] text-muted-foreground">{d.payload?.from || d.source}</span>
          <AuditChip item={d} />
        </div>
      </div>
      <AgeChip iso={waitingSince(d)} />
      <RelativeTime iso={waitingSince(d)} />
    </button>
  );
}

/* ── Orchestrator asks (D7 phase 2) ── */
const ITEM_KIND_META: Record<OperatorItem['kind'], {
  label: string; Icon: typeof Compass;
}> = {
  plan_review: { label: 'plan review', Icon: Compass },
  question: { label: 'question', Icon: MessageCircleQuestion },
  stall: { label: 'stalled — needs you', Icon: OctagonPause },
  continue: { label: 'out of rope — continue?', Icon: Hourglass },
};

function OperatorItemRowItem({ item, active, onSelect }: {
  item: OperatorItem; active: boolean; onSelect: () => void;
}) {
  const { label, Icon } = ITEM_KIND_META[item.kind] ?? ITEM_KIND_META.question;
  return (
    <button
      onClick={onSelect}
      data-active={active}
      className="flex w-full items-start gap-2.5 border-b border-border/40 px-4 py-2.5 text-left transition-colors last:border-b-0 hover:bg-primary/[0.04] data-[active=true]:bg-primary/[0.08]"
    >
      <Icon size={13} className={`mt-0.5 shrink-0 ${item.kind === 'stall' ? 'text-destructive' : 'text-muted-foreground'}`} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium text-foreground">{item.body || '(empty)'}</p>
        <p className="mt-0.5 truncate text-[0.667rem] text-muted-foreground">
          {item.agent_id} · {label}
          {/* The ask is blocking a task; without naming it the operator sees a
              question with nothing connecting it to the stalled work. */}
          {item.task_id && ` · blocks ${item.task_title || item.task_id}`}
        </p>
      </div>
      <AgeChip iso={item.created_at} />
      <RelativeTime iso={item.created_at} />
    </button>
  );
}

function OperatorItemPane({ item, resolved, onDone, onOpenTask, onOpenSession, answerOperatorItem }: {
  item: OperatorItem; resolved?: boolean; onDone: () => void;
  onOpenTask?: (taskId: string) => void;
  onOpenSession?: (sessionKey: string) => void;
  answerOperatorItem: Actions['answerOperatorItem'];
}) {
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [acting, setActing] = useState<'' | 'approve' | 'revise' | 'answer' | 'decline'>('');
  const isPlan = item.kind === 'plan_review';
  // A window grant is a yes/no, not an answer — the run asked for rope, not
  // for guidance, so the note is optional and both buttons are always live.
  const isContinue = item.kind === 'continue';
  const { label } = ITEM_KIND_META[item.kind] ?? ITEM_KIND_META.question;
  // The discussion door: a lane exists AND is still writable. `lane_open` is
  // null for tier-2/degraded-tier-3 items with no lane at all — those render
  // exactly as before. A closed lane (concluded, or its session went
  // terminal some other way) also falls back to the plain box: there is
  // nothing left to join.
  const hasOpenLane = Boolean(item.discussion_session_id) && item.lane_open === true;
  const [showAnswerBox, setShowAnswerBox] = useState(false);

  const act = useCallback(async (kind: 'approve' | 'revise' | 'answer' | 'decline') => {
    setActing(kind); setError('');
    try {
      if (kind === 'approve') await answerOperatorItem(item.id, text.trim(), 'approved');
      else if (kind === 'revise') await answerOperatorItem(item.id, text.trim(), 'revise');
      else if (kind === 'decline') await answerOperatorItem(item.id, text.trim(), 'declined');
      else await answerOperatorItem(item.id, text.trim());
      onDone();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setActing('');
    }
  }, [item.id, text, answerOperatorItem, onDone]);

  // Enter submits the plain "answer" action (the box's default/primary use);
  // Shift+Enter still inserts a newline. The continue/plan panes keep their
  // own dedicated verdicts (approve/decline/revise) click-only.
  const handleKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (isContinue || isPlan) return;
    if (acting !== '' || !text.trim()) return;
    act('answer');
  }, [isContinue, isPlan, acting, text, act]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className="mb-1 flex items-center gap-2">
          <span className="cockpit-badge">{label}</span>
          <span className="text-[0.733rem] text-muted-foreground">{item.agent_id}</span>
          <RelativeTime iso={item.created_at} />
        </div>

        <DetailHeading>{isPlan ? `${item.agent_id}'s plan` : item.kind === 'stall' ? 'Why the loop paused' : isContinue ? 'Why the run stopped' : `${item.agent_id}'s question`}</DetailHeading>
        <p className="whitespace-pre-wrap cockpit-wrap text-[0.8rem] leading-relaxed text-foreground/85">{item.body}</p>

        {/* The email the ask is about, expandable like a dismissal's — a
            question about an email is unanswerable without the email. */}
        {item.source_email && (
          <div className="mt-4">
            <DetailHeading>Source {sourceLabel([item.source_email])}</DetailHeading>
            <EmailCard item={item.source_email} />
          </div>
        )}

        {/* What this ask is holding up. Since tier 2 any agent can ask, and the
            run it parked sits in REVIEW until this is answered — so answering
            here should read as "this unblocks that". */}
        {item.task_id && (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="text-[0.733rem] text-muted-foreground">Blocks</span>
            {onOpenTask ? (
              <Button
                variant="outline"
                size="xs"
                onClick={() => onOpenTask(item.task_id as string)}
              >
                {item.task_title || item.task_id}
                <ArrowRight size={12} />
              </Button>
            ) : (
              <span className="cockpit-badge">{item.task_title || item.task_id}</span>
            )}
          </div>
        )}

        {hasOpenLane ? (
          /* Tier 3, lane still open: the agent judged a one-line answer would
             not unblock it and opened a live conversation. That conversation
             is the primary door — join it in Chat. The answer field still
             works (orchestration.answer_item delivers it into the lane,
             resumes the paused run, and closes the lane) but it ends the
             discussion in one exchange, so it is demoted behind an explicit
             control rather than looking like the normal way to reply. */
          <div className="mt-5 rounded-lg border border-primary/40 bg-primary/5 p-3">
            <p className="text-[0.8rem] font-semibold text-foreground">
              {item.agent_id} opened a discussion for this
            </p>
            <p className="mt-1 text-[0.733rem] text-muted-foreground">
              It judged that a single answer would not unblock it. Join the
              conversation to go back and forth with it.
            </p>
            {onOpenSession && (
              <Button
                variant="outline"
                size="sm"
                className="mt-2.5 w-full border-primary/40 bg-primary/10 text-primary hover:bg-primary/16"
                onClick={() => onOpenSession(`agent:${item.agent_id}:${item.discussion_session_id}`)}
              >
                <MessageCircleQuestion size={13} />
                Join the discussion
              </Button>
            )}
            {!showAnswerBox && (
              <button
                type="button"
                onClick={() => setShowAnswerBox(true)}
                className="mt-2 text-[0.7rem] text-muted-foreground underline decoration-dotted underline-offset-2 hover:text-foreground"
              >
                Answer & close the discussion instead
              </button>
            )}
          </div>
        ) : item.discussion_session_id ? (
          /* Tier 3, lane already closed some other way: the answer field is
             the only lever left. */
          <div className="mt-5 rounded-lg border border-border/60 bg-muted/20 p-3">
            <p className="text-[0.733rem] text-muted-foreground">
              {item.agent_id} had opened a discussion for this, but that
              conversation is no longer open. Your answer below resumes the
              paused run as trusted guidance.
            </p>
          </div>
        ) : (
          <p className="mt-5 text-[0.733rem] text-muted-foreground">
            {isPlan
              ? 'Approving lets the orchestrator assign the planned work; sending it back replans from your note. Every world change the plan leads to still parks here for your approval.'
              : isContinue
              ? 'Continuing gives the run another window of the same size with its work intact — it changes nothing in the world by itself, and anything it reaches for still parks here for your approval. Declining ends the run and fails the task.'
              : 'Your answer resumes the paused run as trusted guidance.'}
          </p>
        )}
      </div>

      {resolved ? (
        <ResolvedNotice>
          Closed while you were reading — answered from the chat lane, or
          resolved with its task. Nothing here awaits you; it stays on screen
          until you select something else.
        </ResolvedNotice>
      ) : hasOpenLane && !showAnswerBox ? (
        <div className="shrink-0 border-t border-border/40 p-4">
          <p className="text-[0.7rem] text-muted-foreground">
            Answering here ends the conversation — it delivers your reply,
            resumes the paused run, and closes the lane in one exchange.
          </p>
        </div>
      ) : (
      <div className="shrink-0 border-t border-border/40 p-4">
        {hasOpenLane && (
          <p className="mb-2 text-[0.7rem] text-muted-foreground">
            Answering here ends the conversation — your reply is delivered
            into the lane, the paused run resumes with it, and the lane
            closes.
          </p>
        )}
        {error && <p className="mb-2 text-[0.733rem] text-destructive">{error}</p>}
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={item.discussion_session_id
            ? 'Answer here — delivered into the conversation the agent opened; the paused task resumes with it'
            : isContinue
            ? 'Optional note — recorded with your decision'
            : isPlan
            ? 'Optional note when approving — required to send the plan back for revision'
            : 'Your answer (required) — it resumes the run as trusted guidance'}
          rows={2}
          onKeyDown={handleKeyDown}
          className="mb-2 w-full resize-none rounded-lg border border-border/60 bg-background px-2.5 py-2 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-1 focus:ring-primary/50"
        />
        <div className="flex items-center gap-2">
          {isContinue ? (
            <>
              <Button
                variant="outline"
                onClick={() => act('approve')}
                disabled={acting !== ''}
                className="flex-1 border-green/30 bg-green/8 text-green hover:bg-green/12"
              >
                <Check size={14} />
                {acting === 'approve' ? 'Continuing…' : 'Continue'}
              </Button>
              <Button
                variant="outline"
                onClick={() => act('decline')}
                disabled={acting !== ''}
                className="flex-1 border-destructive/22 bg-destructive/8 text-destructive hover:bg-destructive/14"
              >
                <X size={14} />
                {acting === 'decline' ? 'Ending…' : 'Decline'}
              </Button>
            </>
          ) : isPlan ? (
            <>
              <Button
                variant="outline"
                onClick={() => act('approve')}
                disabled={acting !== ''}
                className="flex-1 border-green/30 bg-green/8 text-green hover:bg-green/12"
              >
                <Check size={14} />
                {acting === 'approve' ? 'Approving…' : 'Approve plan'}
              </Button>
              <Button
                variant="outline"
                onClick={() => act('revise')}
                disabled={acting !== '' || !text.trim()}
                className="flex-1 border-destructive/22 bg-destructive/8 text-destructive hover:bg-destructive/14"
              >
                <RotateCcw size={14} />
                {acting === 'revise' ? 'Sending…' : 'Send back'}
              </Button>
            </>
          ) : (
            <Button
              variant="outline"
              onClick={() => act('answer')}
              disabled={acting !== '' || !text.trim()}
              className="flex-1 border-green/30 bg-green/8 text-green hover:bg-green/12"
            >
              <Check size={14} />
              {acting === 'answer' ? 'Sending…' : 'Send answer'}
            </Button>
          )}
        </div>
      </div>
      )}
    </div>
  );
}

/**
 * Contract refs (target_ref, source_ref) can be strings or structured
 * objects like {system, id, read_version} — render either as a stable
 * label, never as a raw React child (minified error #31).
 */
function refLabel(ref: unknown): string {
  if (ref == null) return '';
  if (typeof ref === 'string') return ref;
  if (typeof ref === 'object') {
    const r = ref as Record<string, unknown>;
    const base = [r.system, r.id].filter(Boolean).map(String).join(':');
    const ver = r.read_version && r.read_version !== 'unknown' ? ` @${String(r.read_version)}` : '';
    return base ? base + ver : JSON.stringify(ref);
  }
  return String(ref);
}

/* ── Shared detail bits ── */
/** What the auditor read before its verdict: one line per read-tool call. An
 *  audit that made none says so, because a concur with no check rests on the
 *  mail alone. */
function AuditChecks({ audit }: { audit: AuditRecord }) {
  if (!audit.checks) return null;
  if (audit.checks.length === 0) {
    return <p className="mt-1 text-[0.72rem] text-muted-foreground">Checked: nothing beyond the source it was given.</p>;
  }
  return (
    <ul className="mt-1 space-y-0.5 text-[0.72rem] text-muted-foreground">
      {audit.checks.map((c, i) => (
        <li key={i} className="font-mono break-all">
          Checked: {c.tool}({Object.entries(c.args ?? {}).map(([k, v]) => `${k}=${v}`).join(', ')})
        </li>
      ))}
    </ul>
  );
}

function DetailHeading({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="mb-1.5 mt-5 text-[0.667rem] font-semibold uppercase tracking-[0.14em] text-muted-foreground first:mt-0">
      {children}
    </h3>
  );
}

function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="overflow-x-auto whitespace-pre-wrap cockpit-wrap rounded-lg bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

function DiffBlock({ diff }: { diff: string }) {
  return (
    <pre className="overflow-x-auto whitespace-pre-wrap cockpit-wrap rounded-lg bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed">
      {diff.split('\n').map((line, i) => (
        <div
          key={i}
          className={
            line.startsWith('+') && !line.startsWith('+++') ? 'text-green'
            : line.startsWith('-') && !line.startsWith('---') ? 'text-destructive'
            : line.startsWith('@@') ? 'text-primary'
            : 'text-foreground/80'
          }
        >
          {line || ' '}
        </div>
      ))}
    </pre>
  );
}

/** graph.add_episode: the episode body as a quoted claim, the routing fields
 *  as labelled rows (scope already renders as a badge above), anything else
 *  collapsed — an operator approving a graph write should read the claim,
 *  not decode JSON for it. */
function EpisodeBlock({ args }: { args: Record<string, unknown> }) {
  const { episode_body, source_description, name, ...rest } = args;
  delete rest.scope; // rendered as a badge above, not repeated here
  delete rest.for_agent; // part of the same badge
  return (
    <div className="space-y-1.5">
      {typeof episode_body === 'string' && (
        <blockquote className="whitespace-pre-wrap cockpit-wrap rounded-lg border-l-2 border-primary/40 bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
          {episode_body}
        </blockquote>
      )}
      {(name != null || source_description != null) && (
        <dl className="space-y-0.5 text-[0.7rem] text-foreground/80">
          {name != null && (
            <div><dt className="inline font-semibold text-muted-foreground">name: </dt><dd className="inline">{String(name)}</dd></div>
          )}
          {source_description != null && (
            <div><dt className="inline font-semibold text-muted-foreground">source: </dt><dd className="inline">{String(source_description)}</dd></div>
          )}
        </dl>
      )}
      {Object.keys(rest).length > 0 && (
        <details className="text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

/** graph.create_edge / graph.update_edge: the fact as a quoted claim and the
 *  validity window as labelled rows. The window is part of what the operator
 *  approves — on create, an omitted valid_at is stamped by the Executor as
 *  becoming true TODAY — so it must be readable, not buried in the JSON. */
function EdgeArgsBlock({ args, isCreate }: { args: Record<string, unknown>; isCreate: boolean }) {
  const { fact, name, valid_at, invalid_at, clear_valid, clear_invalid, ...rest } = args;
  const bound = (v: unknown, cleared: unknown, absent: string) =>
    cleared ? 'cleared' : v != null ? String(v) : absent;
  return (
    <div className="space-y-1.5">
      {typeof fact === 'string' && (
        <blockquote className="whitespace-pre-wrap cockpit-wrap rounded-lg border-l-2 border-primary/40 bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
          {fact}
        </blockquote>
      )}
      <dl className="space-y-0.5 text-[0.7rem] text-foreground/80">
        {name != null && (
          <div><dt className="inline font-semibold text-muted-foreground">relationship: </dt><dd className="inline">{String(name)}</dd></div>
        )}
        <div>
          <dt className="inline font-semibold text-muted-foreground">valid from: </dt>
          <dd className="inline">{bound(valid_at, clear_valid, isCreate ? 'not given — stamped as becoming true today' : 'unchanged')}</dd>
        </div>
        <div>
          <dt className="inline font-semibold text-muted-foreground">invalid at: </dt>
          <dd className="inline">{bound(invalid_at, clear_invalid, isCreate ? 'none — still valid' : 'unchanged')}</dd>
        </div>
      </dl>
      {Object.keys(rest).length > 0 && (
        <details className="text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

/** skill.create / an undiffable skill.doc_add: readable content, no version
 *  to compare against. */
function SkillDocBlock({ args }: { args: Record<string, unknown> }) {
  const content = String(args.guidance_content ?? args.content ?? '');
  const heading = String(args.title ?? args.doc_key ?? '');
  return (
    <div>
      {heading && <p className="mb-1 text-[0.7rem] font-semibold text-foreground/90">{heading}</p>}
      <pre className="overflow-x-auto whitespace-pre-wrap cockpit-wrap rounded-lg bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
        {content}
      </pre>
    </div>
  );
}

/** loe.create: the draft goal through the same tile the chat marker renders
 *  (GoalPreviewCard), plus whatever routing args the card doesn't cover
 *  (agent_id, loe_id/id) as labelled fields — same pattern as EpisodeBlock. */
function LoeCreateBlock({ args }: { args: Record<string, unknown> }) {
  const { name, cadence, questions, thresholds, agent_id, loe_id, id, ...rest } = args;
  if (typeof name !== 'string' || !name) return <JsonBlock value={args} />;
  const preview: GoalPreviewData = {
    name,
    ...(typeof cadence === 'string' ? { cadence } : {}),
    ...(Array.isArray(questions) ? { questions: questions.filter((q): q is string => typeof q === 'string') } : {}),
    ...(typeof thresholds === 'string' ? { thresholds } : {}),
  };
  return (
    <div className="space-y-1.5">
      <GoalPreviewCard preview={preview} />
      {(agent_id != null || loe_id != null || id != null) && (
        <dl className="space-y-0.5 text-[0.7rem] text-foreground/80">
          {agent_id != null && (
            <div><dt className="inline font-semibold text-muted-foreground">agent: </dt><dd className="inline">{String(agent_id)}</dd></div>
          )}
          {(loe_id ?? id) != null && (
            <div><dt className="inline font-semibold text-muted-foreground">id: </dt><dd className="inline">{String(loe_id ?? id)}</dd></div>
          )}
        </dl>
      )}
      {Object.keys(rest).length > 0 && (
        <details className="text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

/** mail.create_rule: a standing auto-dismiss rule an agent drafted (or the
 *  operator created directly). The server-generated `description` reads
 *  aloud as the plain-words summary; criteria/exceptions are labelled rows
 *  (JSON is not a review surface for a rule the operator has to trust
 *  indefinitely); queued_matches + apply_to_queued tell the operator whether
 *  approving this also folds mail sitting in the queue right now; samples
 *  are the same from/subject/date shape the preview endpoint returns. */
function MailCreateRuleBlock({ args }: { args: Record<string, unknown> }) {
  const {
    criteria, exceptions, description, reason, apply_to_queued, queued_matches, samples,
    ...rest
  } = args;
  const criteriaObj = (criteria && typeof criteria === 'object' ? criteria as Record<string, unknown> : {});
  const exceptionsObj = (exceptions && typeof exceptions === 'object' ? exceptions as Record<string, unknown> : {});
  const sampleRows = Array.isArray(samples)
    ? samples.filter((s): s is { from?: unknown; subject?: unknown; date?: unknown } => s != null && typeof s === 'object')
    : [];
  delete rest.criteria; delete rest.exceptions; delete rest.description;
  delete rest.reason; delete rest.apply_to_queued; delete rest.queued_matches; delete rest.samples;

  const criteriaRows = (obj: Record<string, unknown>) =>
    Object.entries(obj).filter(([, v]) => v != null && v !== '');

  return (
    <div className="space-y-1.5">
      {typeof description === 'string' && description && (
        <blockquote className="whitespace-pre-wrap cockpit-wrap rounded-lg border-l-2 border-primary/40 bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
          {description}
        </blockquote>
      )}
      {typeof reason === 'string' && reason && (
        <p className="text-[0.7rem] text-foreground/80"><span className="font-semibold text-muted-foreground">reason: </span>{reason}</p>
      )}
      {criteriaRows(criteriaObj).length > 0 && (
        <dl className="space-y-0.5 text-[0.7rem] text-foreground/80">
          <dt className="font-semibold text-muted-foreground">criteria:</dt>
          {criteriaRows(criteriaObj).map(([k, v]) => (
            <div key={k} className="pl-2"><dt className="inline font-semibold text-muted-foreground">{k}: </dt><dd className="inline">{String(v)}</dd></div>
          ))}
        </dl>
      )}
      {criteriaRows(exceptionsObj).length > 0 && (
        <dl className="space-y-0.5 text-[0.7rem] text-foreground/80">
          <dt className="font-semibold text-muted-foreground">exceptions:</dt>
          {criteriaRows(exceptionsObj).map(([k, v]) => (
            <div key={k} className="pl-2"><dt className="inline font-semibold text-muted-foreground">{k}: </dt><dd className="inline">{String(v)}</dd></div>
          ))}
        </dl>
      )}
      <p className="text-[0.7rem] text-foreground/80">
        <span className="font-semibold text-muted-foreground">queued matches now: </span>
        {typeof queued_matches === 'number' ? queued_matches : 0}
        {' — '}
        {apply_to_queued
          ? 'will be dismissed on approval'
          : 'will NOT be dismissed on approval (rule applies going forward only)'}
      </p>
      {sampleRows.length > 0 && (
        <ul className="space-y-1">
          {sampleRows.map((s, i) => (
            <li key={i} className="text-[0.667rem] text-muted-foreground">
              {String(s.from ?? '')} — {String(s.subject ?? '')} ({String(s.date ?? '')})
            </li>
          ))}
        </ul>
      )}
      {Object.keys(rest).length > 0 && (
        <details className="text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

/** mcp.sync_source: one DiffBlock per synced file, headed by its path. Falls
 *  back to raw JSON if the backend sent no diffs (shouldn't happen — guards
 *  against a payload shape mismatch rather than rendering nothing). */
function McpSyncBlock({ diffs, args }: { diffs: { path: string; diff: string }[]; args: Record<string, unknown> }) {
  if (diffs.length === 0) return <JsonBlock value={args} />;
  return (
    <div className="space-y-2">
      {diffs.map((d) => (
        <div key={d.path}>
          <p className="mb-1 font-mono text-[0.7rem] text-foreground/90">{d.path}</p>
          <DiffBlock diff={d.diff} />
        </div>
      ))}
    </div>
  );
}

/** mcp.server_register (DL-233): the URL is what the operator is approving —
 *  where the proxy will send every call to this server's tools — so it leads,
 *  in full, beside the transport; the name, description and id follow. */
function McpRegisterBlock({ args }: { args: Record<string, unknown> }) {
  const { url, transport, server_id, display_name, description, ...rest } = args;
  if (typeof url !== 'string') return <JsonBlock value={args} />;
  return (
    <div className="space-y-1.5">
      <p className="text-[0.7rem] text-foreground/80">
        <span className="font-semibold text-muted-foreground">URL: </span>
        <span className="wrap-anywhere font-mono text-foreground/90">{url}</span>
        {typeof transport === 'string' && <span className="cockpit-badge ml-2">{transport}</span>}
      </p>
      {typeof display_name === 'string' && display_name && (
        <p className="text-[0.7rem] text-foreground/80">
          <span className="font-semibold text-muted-foreground">name: </span>{display_name}
          {typeof server_id === 'string' && <span className="ml-2 font-mono text-muted-foreground">({server_id})</span>}
        </p>
      )}
      {typeof description === 'string' && description && (
        <blockquote className="whitespace-pre-wrap cockpit-wrap rounded-lg border-l-2 border-primary/40 bg-muted/40 p-2.5 text-[0.7rem] leading-relaxed text-foreground/90">
          {description}
        </blockquote>
      )}
      {Object.keys(rest).length > 0 && (
        <details className="text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

function isPlanList(cap: string): boolean {
  return cap === 'plan.record_day' || cap === 'plan.record_review';
}
const PLAN_ITEM_KEYS = ['issue_key', 'reason'];
const PLAN_OUTCOME_KEYS = ['issue_key', 'done', 'actual_hours', 'note'];

/** plan.record_day / plan.record_review: the ranked list (or the outcomes) as
 *  the operator reads it — each issue by its live card (key, summary, status,
 *  due date, link) with the agent's reason or the reported outcome under it.
 *  The agent sends keys only (the Executor re-reads the numbers), so without
 *  the card a plan is a list of bare ids. Falls back to raw JSON when the
 *  list is missing or malformed. */
function PlanBlock({ args, listKey, issues, proposedAt }: {
  args: Record<string, unknown>;
  listKey: 'items' | 'outcomes';
  issues?: Record<string, JiraIssueSnapshot>;
  proposedAt?: string | null;
}) {
  const { date, [listKey]: list, ...rest } = args;
  if (!Array.isArray(list) || list.length === 0
    || !list.every((e) => isRecord(e) && typeof e.issue_key === 'string')) {
    return <JsonBlock value={args} />;
  }
  const entries = list as Record<string, unknown>[];
  return (
    <div data-testid="plan-block">
      {typeof date === 'string' && (
        <p className="mb-1.5 text-[0.7rem] text-foreground/80">
          <span className="font-semibold text-muted-foreground">
            {listKey === 'items' ? 'plan for: ' : 'review of: '}
          </span>
          {date}
        </p>
      )}
      <ol className="space-y-2">
        {entries.map((e, n) => {
          const key = String(e.issue_key).trim();
          const { reason, done, actual_hours, note } = e;
          const known = listKey === 'items' ? PLAN_ITEM_KEYS : PLAN_OUTCOME_KEYS;
          const unexpected = Object.keys(e).some((k) => !known.includes(k));
          return (
            <li key={`${key}-${n}`} className="flex gap-2" data-testid="plan-entry">
              {listKey === 'items' && (
                <span className="mt-1.5 w-5 shrink-0 text-right font-mono text-[0.7rem] text-muted-foreground">{n + 1}.</span>
              )}
              <div className="min-w-0 flex-1">
                <IssueCard issueKey={key} issue={issues?.[key]} proposedAt={proposedAt} />
                {listKey === 'outcomes' && (
                  <p className="px-1 text-[0.733rem] leading-relaxed text-foreground/85">
                    <span className="cockpit-badge mr-1.5">{done === true ? 'done' : done === false ? 'not done' : 'done: ?'}</span>
                    {typeof actual_hours === 'number' && <span className="mr-1.5 text-muted-foreground">{actual_hours}h actual</span>}
                    {typeof note === 'string' && note}
                  </p>
                )}
                {listKey === 'items' && typeof reason === 'string' && reason && (
                  <p className="px-1 text-[0.733rem] leading-relaxed text-foreground/85">{reason}</p>
                )}
                {/* Anything the list shape does not name is shown as sent, never dropped. */}
                {unexpected && <JsonBlock value={e} />}
              </div>
            </li>
          );
        })}
      </ol>
      {Object.keys(rest).length > 0 && (
        <details className="mt-1.5 text-[0.7rem] text-muted-foreground">
          <summary className="cursor-pointer">other arguments</summary>
          <JsonBlock value={rest} />
        </details>
      )}
    </div>
  );
}

/** What to call a work item in the reviewer's source pane. `kind` is what the
 *  ledger routed on; anything unset is email, the column's default. */
function sourceLabel(items: WorkItem[]): string {
  const kinds = new Set(items.map((i) => i.kind || 'email'));
  if (kinds.size === 1 && kinds.has('document')) return 'document';
  if (kinds.size > 1) return 'item';
  return 'email';
}

function EmailCard({ item }: { item: WorkItem }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mb-2 rounded-lg border border-border/40">
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-primary/[0.04]"
      >
        <ChevronDown size={12} className={`shrink-0 text-muted-foreground transition-transform ${open ? '' : '-rotate-90'}`} />
        <span className="min-w-0 flex-1 truncate text-xs text-foreground">
          {item.subject || (item.kind === 'document' ? '(untitled document)' : '(no subject)')}
        </span>
        <span className="shrink-0 text-[0.667rem] text-muted-foreground">{item.payload?.from}</span>
      </button>
      {open && (
        <div className="whitespace-pre-wrap cockpit-wrap border-t border-border/40 px-3 py-2 text-[0.733rem] leading-relaxed text-foreground/85">
          {item.payload?.text || '(content not hydrated)'}
        </div>
      )}
    </div>
  );
}

/** Jira issue keys an action names: its target plus the argument-side
 *  counterparts (the other end of a link, a plan's ranked items, a review's
 *  outcomes, a work block's issue) — the same places the server reads
 *  (`_jira_keys_in`); keep the two equal. */
const JIRA_KEY_ARGS = ['issue_key', 'from_key', 'to_key'];
const JIRA_KEY_LIST_ARGS = ['items', 'outcomes'];
function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}
function jiraKeysOf(a: ProposalAction): string[] {
  const keys: string[] = [];
  const add = (v: unknown) => {
    if (typeof v !== 'string') return;
    const k = v.trim();
    if (k && !keys.includes(k)) keys.push(k);
  };
  const ref = a.target_ref;
  if (ref && typeof ref === 'object' && ref.system === 'jira') add(ref.id);
  const args = a.arguments ?? {};
  for (const k of JIRA_KEY_ARGS) add(args[k]);
  for (const k of JIRA_KEY_LIST_ARGS) {
    const entries = args[k];
    if (Array.isArray(entries)) for (const e of entries) if (isRecord(e)) add(e.issue_key);
  }
  if (isRecord(args.plan)) add(args.plan.issue_key);
  return keys;
}

/** The issue behind a `jira:KEY` reference — key, summary, status, due date,
 *  a link out, and the description on expand. Mirrors EmailCard: the source,
 *  read live, next to the agent's claim about it. */
function IssueCard({ issueKey, issue, proposedAt }: {
  issueKey: string; issue?: JiraIssueSnapshot; proposedAt?: string | null;
}) {
  const [open, setOpen] = useState(false);
  const changed = !!(issue?.updated && proposedAt && new Date(issue.updated) > new Date(proposedAt));
  return (
    <div className="mb-1.5 rounded-lg border border-border/40" data-testid="jira-issue-card">
      <div className="flex items-center gap-2 px-3 py-1.5">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left hover:bg-primary/[0.04]"
          disabled={!issue?.description}
        >
          <ChevronDown size={12} className={`shrink-0 text-muted-foreground transition-transform ${open ? '' : '-rotate-90'} ${issue?.description ? '' : 'invisible'}`} />
          <span className="shrink-0 font-mono text-[0.667rem] text-muted-foreground">{issueKey}</span>
          {issue?.error ? (
            <span className="min-w-0 truncate text-xs text-yellow-600 dark:text-yellow-400" title={issue.error}>
              live issue unavailable: {issue.error}
            </span>
          ) : issue ? (
            <span className="min-w-0 truncate text-xs text-foreground">{issue.summary || '(no summary)'}</span>
          ) : (
            <span className="text-xs text-muted-foreground">(not read)</span>
          )}
        </button>
        {issue && !issue.error && (
          <>
            {issue.status && <span className="cockpit-badge shrink-0">{issue.status}</span>}
            {issue.due_date && <span className="shrink-0 text-[0.667rem] text-muted-foreground">due {issue.due_date}</span>}
            {changed && (
              <span
                className="cockpit-badge shrink-0 text-yellow-600 dark:text-yellow-400"
                title={`Jira shows this issue updated at ${issue.updated}, after the proposal was drafted — the agent's claims may be stale.`}
              >
                changed since proposed
              </span>
            )}
            {issue.url && (
              <a href={issue.url} target="_blank" rel="noreferrer" title="Open in Jira"
                 className="shrink-0 text-muted-foreground hover:text-foreground">
                <ExternalLink size={12} />
              </a>
            )}
          </>
        )}
      </div>
      {open && issue?.description && (
        <div className="whitespace-pre-wrap cockpit-wrap border-t border-border/40 px-3 py-2 text-[0.733rem] leading-relaxed text-foreground/85">
          {[issue.issue_type, issue.priority, issue.assignee ? `assignee ${issue.assignee}` : 'unassigned',
            issue.labels?.length ? `labels ${issue.labels.join(', ')}` : null].filter(Boolean).join(' · ')}
          {'\n\n'}{issue.description}
        </div>
      )}
    </div>
  );
}

/* ── Proposal detail pane ── */
/** Argument keys worth reading aloud — the prose an operator reviews, not ids and flags. */
const SPOKEN_ARG_KEYS = ['subject', 'body', 'comment', 'text', 'summary', 'description', 'episode_body', 'fact', 'title'];

/** The proposal as a spoken brief: what, why the auditor thinks so, each action's prose, expected effect. */
function proposalSpeech(d: ProposalDetail): string {
  const parts = [`${d.agent_id} proposes: ${d.intent}`];
  if (d.audit?.rationale) parts.push(`Auditor ${d.audit.verdict}s: ${d.audit.rationale}`);
  for (const a of d.actions) {
    parts.push(`Action: ${a.capability.split('@')[0].replace(/[._]/g, ' ')}.`);
    for (const k of SPOKEN_ARG_KEYS) {
      const v = a.arguments?.[k];
      if (typeof v === 'string' && v.trim()) parts.push(`${k}: ${v}`);
    }
  }
  if (d.expected_effect) parts.push(`Expected effect: ${d.expected_effect}`);
  return parts.join('\n\n');
}

type GraphKnownState =
  | { state: 'loading' }
  | { state: 'ok'; data: GraphKnown }
  | { state: 'error'; reason: string };

/** "valid from 2 Jan 2026" / "ended 5 Mar 2026" — the fact's own window, when it has one. */
function validityText(f: { valid_at?: string | null; invalid_at?: string | null }): string {
  const day = (iso: string) => {
    const at = new Date(iso);
    return Number.isNaN(at.getTime())
      ? iso
      : at.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  };
  return [
    f.valid_at ? `valid from ${day(f.valid_at)}` : '',
    f.invalid_at ? `ended ${day(f.invalid_at)}` : '',
  ].filter(Boolean).join(' · ');
}

/** What the graph already holds about a pending proposal's episodes, fetched
 *  lazily when the pane opens. ADVISORY: it never gates a decision, and the
 *  card renders without waiting for it. `enabled` is false for a decided
 *  proposal and for one with no episode — no request is made then. */
function useGraphKnown(id: string, enabled: boolean, getGraphKnown: Actions['getGraphKnown']) {
  const [result, setResult] = useState<GraphKnownState>({ state: 'loading' });
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    getGraphKnown(id).then(
      (data) => { if (alive) setResult({ state: 'ok', data }); },
      (e: unknown) => {
        if (alive) setResult({ state: 'error', reason: e instanceof Error ? e.message : String(e) });
      },
    );
    return () => { alive = false; };
  }, [id, enabled, getGraphKnown]);
  return result;
}

/** "Graph already holds": the facts and entities the graph has near this
 *  episode's subject, so a restatement or a differently-named entity shows at
 *  review. A failed read is a warning with its reason, never the empty state. */
function GraphKnownBlock({ result, episode }: { result: GraphKnownState; episode?: GraphKnownEpisode }) {
  const body = () => {
    if (result.state === 'loading') {
      return <p className="text-[0.7rem] text-muted-foreground">checking the graph…</p>;
    }
    if (result.state === 'error') {
      return (
        <div className="flex items-start gap-2 text-[0.7rem] text-yellow-600 dark:text-yellow-400">
          <ShieldAlert size={12} className="mt-0.5 shrink-0" />
          {/* The API's own message already opens "graph unavailable: " — say it once. */}
          <span><span className="font-semibold">graph unavailable</span> — {result.reason.replace(/^graph unavailable:\s*/i, '')}</span>
        </div>
      );
    }
    if (!episode || (episode.facts.length === 0 && episode.entities.length === 0)) {
      return <p className="text-[0.7rem] text-muted-foreground">nothing found in the graph for this episode&apos;s subject</p>;
    }
    return (
      <div className="space-y-1.5">
        {episode.facts.length > 0 && (
          <ul className="space-y-1">
            {episode.facts.map((f) => {
              const when = validityText(f);
              return (
                <li key={f.uuid} className="text-[0.7rem] leading-relaxed text-foreground/85">
                  <span className="cockpit-wrap">{f.fact}</span>
                  {when && <span className="ml-1.5 text-muted-foreground">({when})</span>}
                </li>
              );
            })}
          </ul>
        )}
        {episode.entities.length > 0 && (
          <ul className="space-y-1">
            {episode.entities.map((n) => (
              <li key={n.uuid} className="text-[0.7rem] leading-relaxed text-foreground/85">
                <span className="font-semibold">{n.name}</span>
                {n.summary && <span className="line-clamp-3 cockpit-wrap text-muted-foreground">{n.summary}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  };
  return (
    <div
      data-testid="graph-known"
      className="mt-1.5 rounded-lg border border-border/40 p-2.5"
    >
      <div className="mb-1 text-[0.667rem] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
        Graph already holds
      </div>
      {body()}
    </div>
  );
}

function ProposalPane({
  id, pendingGone, onDone, onOpenSession, getProposal, getGraphKnown, approve, reject, dismiss, retryWaiting,
}: {
  id: string;
  /** No longer in the pending list nor history — decided out from under the
   *  operator (task cancel → WITHDRAWN, etc.). Triggers a silent refetch so
   *  the pane swaps its action row for the decided-status footer. */
  pendingGone?: boolean;
  onDone: () => void;
  onOpenSession?: (sessionKey: string) => void;
  getProposal: Actions['getProposal'];
  getGraphKnown: Actions['getGraphKnown'];
  approve: Actions['approve'];
  reject: Actions['reject'];
  dismiss: Actions['dismiss'];
  retryWaiting: Actions['retryWaiting'];
}) {
  const [detail, setDetail] = useState<ProposalDetail | null>(null);
  const [confirmRetry, setConfirmRetry] = useState(false);
  const [retryNote, setRetryNote] = useState('');
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const [acting, setActing] = useState<'' | 'approve' | 'reject' | 'dismiss' | 'retry'>('');

  useEffect(() => {
    let alive = true;
    setDetail(null); setError(''); setFeedback('');
    getProposal(id).then(
      (d) => { if (alive) setDetail(d); },
      (e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)); },
    );
    return () => { alive = false; };
  }, [id, getProposal]);

  // Re-load in place when the proposal is decided elsewhere: the detail keeps
  // rendering (never kick the reader out), only its status/footer update.
  useEffect(() => {
    if (!pendingGone) return;
    let alive = true;
    getProposal(id).then(
      (d) => { if (alive) setDetail(d); },
      () => {}, // keep the last-loaded detail on a transient fetch error
    );
    return () => { alive = false; };
  }, [pendingGone, id, getProposal]);

  // The decision is recorded long before the rpc returns — approve waits on
  // the write, reject used to wait on the whole redraft — and past the rpc
  // timeout `act` never reaches onDone, leaving the decided record on screen
  // with no action row and nowhere to show the error (2026-09-12). If the
  // proposal leaves pending while THIS pane's action is in flight, that is
  // our decision landing: close. Decided elsewhere (acting idle) stays put —
  // the no-displacement rule.
  useEffect(() => {
    if (pendingGone && acting !== '') onDone();
  }, [pendingGone, acting, onDone]);

  const act = useCallback(async (kind: 'approve' | 'reject' | 'dismiss') => {
    setActing(kind); setError('');
    try {
      if (kind === 'approve') await approve(id);
      else if (kind === 'reject') await reject(id, feedback.trim());
      else await dismiss(id, feedback.trim());
      onDone();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setActing('');
    }
  }, [id, feedback, approve, reject, dismiss, onDone]);

  // Retry now on a waiting proposal. The server retries every unit waiting on
  // the dependency, not just this one, so the copy says "work on <dependency>".
  const actRetry = useCallback(async (dependency: string, includeInterrupted: boolean) => {
    setActing('retry'); setError(''); setRetryNote('');
    try {
      setRetryNote(retryResultText(await retryWaiting(dependency, includeInterrupted)));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setActing('');
    }
  }, [retryWaiting]);

  // Enter reject-only: reject is the one action the typed feedback is FOR, and
  // approve must never fire from the keyboard. Shift+Enter is a newline.
  const handleFeedbackKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (acting !== '' || !feedback.trim()) return;
    act('reject');
  }, [acting, feedback, act]);

  // Only a proposal still awaiting the operator is checked against the graph,
  // and only when it proposes an episode. The pane renders without this.
  const graphKnownWanted = detail?.status === 'AWAITING_HUMAN'
    && detail.actions.some((a) => a.capability.split('@')[0] === 'graph.add_episode');
  const graphKnown = useGraphKnown(id, graphKnownWanted, getGraphKnown);

  if (error && !detail) return <div className="p-6 text-xs text-destructive">{error}</div>;
  if (!detail) return <div className="p-6 text-xs text-muted-foreground">Loading proposal…</div>;

  const flags = detail.policy_flags ?? [];
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className="mb-1 flex items-center gap-2">
          <span className="cockpit-badge">{detail.agent_id}</span>
          <OriginChip p={detail} />
          <RedraftChip p={detail} />
          <ShadowBadges shadow={detail.shadow} />
          <RelativeTime iso={detail.created_at} />
          {/* The run that DRAFTED this. `agent_id` is the drafter, never the
              subject (CLAUDE.md), so the session key is built from it — the
              same pairing the proposal row itself belongs to. */}
          {onOpenSession && detail.session_id && (
            <button
              type="button"
              onClick={() => onOpenSession(`agent:${detail.agent_id}:${detail.session_id}`)}
              title="Open the run that drafted this proposal"
              className="cockpit-badge cursor-pointer underline decoration-dotted underline-offset-2 hover:text-foreground"
            >
              transcript
            </button>
          )}
          <SpeakButton text={proposalSpeech(detail)} className="ml-auto" />
        </div>
        <p className="text-sm font-medium leading-snug text-foreground">{detail.intent}</p>

        <RedraftChain chain={detail.chain} />

        {detail.confidence && (
          <div className="mt-1.5 flex items-center gap-2">
            <span
              className={`cockpit-badge ${
                detail.confidence.level === 'low'
                  ? 'text-yellow-600 dark:text-yellow-400'
                  : detail.confidence.level === 'high'
                    ? 'text-foreground'
                    : 'text-muted-foreground'
              }`}
              title="The agent's OWN confidence in this proposal. Advisory — it gates nothing."
            >
              {detail.confidence.level} confidence
            </span>
            {detail.confidence.rationale && (
              <span className="min-w-0 flex-1 truncate text-[0.7rem] text-muted-foreground" title={detail.confidence.rationale}>
                {detail.confidence.rationale}
              </span>
            )}
          </div>
        )}

        {detail.audit?.rationale && (
          <>
            <DetailHeading>
              Auditor ({detail.audit.verdict}s{detail.audit.operator_hold ? ' · operator hold' : ''})
            </DetailHeading>
            <p className="text-[0.8rem] leading-relaxed text-foreground/85">{detail.audit.rationale}</p>
            <AuditChecks audit={detail.audit} />
          </>
        )}

        {flags.length > 0 && (
          <div className="mt-3 rounded-lg border border-yellow-600/30 bg-yellow-500/8 p-2.5">
            {flags.map((f, i) => (
              <div key={i} className="flex items-start gap-2 py-0.5 text-[0.733rem] text-yellow-600 dark:text-yellow-400">
                <ShieldAlert size={12} className="mt-0.5 shrink-0" />
                <span><span className="font-semibold">{f.policy}:</span> {f.problem}</span>
              </div>
            ))}
          </div>
        )}

        <DetailHeading>Actions</DetailHeading>
        {detail.actions.map((a, i) => {
          const cap = a.capability.split('@')[0];
          return (
          <div key={i} className="mb-2">
            <div className="mb-1 flex items-center gap-2">
              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.7rem] text-foreground/90">{a.capability}</span>
              {a.target_ref != null && <span className="font-mono text-[0.667rem] text-muted-foreground">{refLabel(a.target_ref)}</span>}
              {/* The registry's marks, joined by the server — never the agent's claim. */}
              {a.reversibility === 'irreversible' && (
                <span
                  className="cockpit-badge"
                  data-tone="danger"
                  title="Cannot be undone once it runs. An auditor can never decide this class."
                >
                  irreversible
                </span>
              )}
              {a.requires_acknowledgement === true && (
                <span
                  className="cockpit-badge"
                  title="An override on this capability needs the operator's acknowledgement and runs a shadow period first."
                >
                  acknowledgement class
                </span>
              )}
              {/* D11-r1: scope is a reviewable routing decision, not a detail
                  buried in the args JSON — approving a true fact into the wrong
                  partition is its own kind of mistake. */}
              {cap === 'graph.add_episode' && (typeof a.arguments?.scope === 'string' ? (
                <span
                  className="cockpit-badge"
                  title={a.arguments.scope !== 'private'
                    ? 'Written to the shared team graph — read by every agent.'
                    : typeof a.arguments.for_agent === 'string'
                      ? `Written to ${a.arguments.for_agent}'s private graph partition — read by that agent alone.`
                      : "Written to this agent's own graph partition — read by it alone."}
                >
                  scope: {String(a.arguments.scope)}
                  {/* for_agent is WHO the private rule is about; a private
                      episode about a teammate that omits it lands in the
                      drafter's own partition (the 2026-09-01 mis-scoping). */}
                  {a.arguments.scope === 'private' && typeof a.arguments.for_agent === 'string'
                    && ` → ${a.arguments.for_agent}`}
                </span>
              ) : (
                <span
                  className="cockpit-badge text-yellow-600 dark:text-yellow-400"
                  title="The proposal names no scope argument. The executor refuses a scope-less episode, so approving this will fail at execution — reject it and ask for an explicit 'shared' or 'private'."
                >
                  scope: none given
                </span>
              ))}
            </div>
            {/* A plan action draws its issues itself, each beside its reason. */}
            {!isPlanList(cap) && jiraKeysOf(a).map((k) => (
              <IssueCard key={k} issueKey={k} issue={detail.jira_issues?.[k]} proposedAt={detail.created_at} />
            ))}
            {a.charter_diff ? <DiffBlock diff={a.charter_diff} />
              : cap === 'graph.add_episode' ? (
                <>
                  <EpisodeBlock args={a.arguments ?? {}} />
                  {graphKnownWanted && (
                    <GraphKnownBlock
                      result={graphKnown}
                      episode={graphKnown.state === 'ok'
                        ? graphKnown.data.episodes.find((e) => e.action_index === i)
                        : undefined}
                    />
                  )}
                </>
              )
              : cap === 'graph.create_edge' || cap === 'graph.update_edge'
                ? <EdgeArgsBlock args={a.arguments ?? {}} isCreate={cap === 'graph.create_edge'} />
              : cap === 'skill.doc_add' || cap === 'skill.create'
                ? (a.skill_diff ? <DiffBlock diff={a.skill_diff} /> : <SkillDocBlock args={a.arguments ?? {}} />)
              : cap === 'mcp.sync_source' ? <McpSyncBlock diffs={a.mcp_diffs ?? []} args={a.arguments ?? {}} />
              : cap === 'mcp.server_register' ? <McpRegisterBlock args={a.arguments ?? {}} />
              : cap === 'loe.create' ? <LoeCreateBlock args={a.arguments ?? {}} />
              : cap === 'mail.create_rule' ? <MailCreateRuleBlock args={a.arguments ?? {}} />
              : isPlanList(cap) ? (
                <PlanBlock
                  args={a.arguments ?? {}}
                  listKey={cap === 'plan.record_day' ? 'items' : 'outcomes'}
                  issues={detail.jira_issues}
                  proposedAt={detail.created_at}
                />
              )
              : <JsonBlock value={a.arguments ?? {}} />}
          </div>
          );
        })}

        {detail.expected_effect && (
          <>
            <DetailHeading>Expected effect</DetailHeading>
            <p className="text-[0.8rem] leading-relaxed text-foreground/85">{detail.expected_effect}</p>
          </>
        )}

        <DetailHeading>Evidence</DetailHeading>
        {(detail.evidence ?? []).map((e, i) => (
          <div key={i} className="mb-2 rounded-lg border border-border/40 p-2.5">
            <div className="mb-1 flex min-w-0 flex-wrap items-center gap-2">
              <span className="cockpit-badge">{e.kind}</span>
              {/* A session-id citation (source_session_id in reflection.py's
                  graph.add_episode evidence) belongs to the DRAFTER's own run
                  — same pairing as the transcript button above — so it opens
                  the same way, instead of sitting as dead text. */}
              {typeof e.source_ref === 'string' && e.source_ref.startsWith('sess_') && onOpenSession ? (
                <button
                  type="button"
                  onClick={() => onOpenSession(`agent:${detail.agent_id}:${e.source_ref}`)}
                  title="Open the cited session"
                  className="min-w-0 wrap-anywhere font-mono text-[0.667rem] text-muted-foreground underline decoration-dotted underline-offset-2 hover:text-foreground"
                >
                  {refLabel(e.source_ref)}
                </button>
              ) : (
                e.source_ref != null && <span className="min-w-0 wrap-anywhere font-mono text-[0.667rem] text-muted-foreground">{refLabel(e.source_ref)}</span>
              )}
              {e.citation === 'discovered' && (
                <span className="cockpit-badge" title="The coach found this in the record; you did not select it. Verified as real, not as representative.">discovered</span>
              )}
              {e.citation === 'selected' && (
                <span className="cockpit-badge" title="From the signals you selected for this session.">selected</span>
              )}
              {e.claim_matches_source === false && (
                <span className="cockpit-badge text-destructive" title="The quote was not found in the recorded source, or the cited event does not exist.">unverified quote</span>
              )}
            </div>
            {e.claim && <p className="text-[0.8rem] leading-relaxed text-foreground/85">{e.claim}</p>}
            {e.source_feedback && (
              <p className="mt-1 border-l-2 border-primary/40 pl-2 text-[0.733rem] italic text-foreground/70">
                recorded feedback: “{e.source_feedback}”
              </p>
            )}
          </div>
        ))}

        {(detail.source_emails?.length ?? 0) > 0 && (
          <>
            <DetailHeading>
              Source {sourceLabel(detail.source_emails!)}{detail.source_emails!.length > 1 ? 's' : ''}
            </DetailHeading>
            {detail.source_emails!.map((it) => <EmailCard key={it.id} item={it} />)}
          </>
        )}

        {(detail.folds?.length ?? 0) > 0 && (
          <>
            <DetailHeading>Also resolves (folded)</DetailHeading>
            {detail.folds!.map((it) => <EmailCard key={it.id} item={it} />)}
          </>
        )}
      </div>

      {/* A decided proposal (history) offers nothing to act on — the action
          row only ever applies while it is still AWAITING_HUMAN. */}
      {detail.status === 'AWAITING_HUMAN' ? (
        <div className="shrink-0 border-t border-border/40 p-4">
          {error && <p className="mb-2 text-[0.733rem] text-destructive">{error}</p>}
          <textarea
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder="Rejection feedback (required to reject) — or an optional note for Dismiss"
            rows={2}
            onKeyDown={handleFeedbackKeyDown}
            className="mb-2 w-full resize-none rounded-lg border border-border/60 bg-background px-2.5 py-2 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-1 focus:ring-primary/50"
          />
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              onClick={() => act('approve')}
              disabled={acting !== ''}
              className="flex-1 border-green/30 bg-green/8 text-green hover:bg-green/12"
            >
              <Check size={14} />
              {acting === 'approve' ? 'Executing…' : 'Approve'}
            </Button>
            <Button
              variant="outline"
              onClick={() => act('reject')}
              disabled={acting !== '' || !feedback.trim()}
              className="flex-1 border-destructive/22 bg-destructive/8 text-destructive hover:bg-destructive/14"
            >
              <X size={14} />
              {acting === 'reject' ? 'Sending…' : 'Reject'}
            </Button>
            <Button
              variant="outline"
              onClick={() => act('dismiss')}
              disabled={acting !== ''}
              title="No action needed — closes this out without asking the agent to redraft."
              className="flex-1"
            >
              <Ban size={14} />
              {acting === 'dismiss' ? 'Dismissing…' : 'Dismiss'}
            </Button>
          </div>
        </div>
      ) : detail.status === 'RETRY_PENDING' ? (
        <div className="shrink-0 border-t border-border/40 p-4">
          {error && <p className="mb-2 text-[0.733rem] text-destructive">{error}</p>}
          {detail.waiting && (
            <p className="mb-2 text-[0.733rem] text-foreground/85" data-testid="waiting-detail">
              {waitingSentence(detail.waiting)}
              {detail.waiting.completed_actions > 0
                ? ` · ${detail.waiting.completed_actions} of ${detail.actions.length} actions had landed`
                : ''}
            </p>
          )}
          {retryNote && (
            <p className="mb-2 text-[0.733rem] text-muted-foreground" data-testid="waiting-retry-result">{retryNote}</p>
          )}
          <div className="flex items-center gap-2">
            {/* Retry now. The server retries the whole dependency, so the copy
                is scoped to it. An INTERRUPTED proposal moves only on the
                operator's explicit confirm: a prefix of its actions may already
                have landed (the retry resumes from the last one known complete). */}
            <Button
              variant="outline"
              onClick={() => (detail.waiting?.interrupted
                ? setConfirmRetry(true)
                : void actRetry(detail.waiting?.dependencies[0] ?? 'llm', false))}
              disabled={acting !== ''}
              title={`Probe ${detail.waiting?.dependencies[0] ?? 'llm'} now and retry every unit waiting on it`}
              className="flex-1"
            >
              <RotateCcw size={14} />
              {acting === 'retry'
                ? 'Retrying…'
                : detail.waiting?.interrupted
                  ? `Retry interrupted work on ${detail.waiting.dependencies[0] ?? 'llm'}`
                  : `Retry waiting work on ${detail.waiting?.dependencies[0] ?? 'llm'}`}
            </Button>
            <Button
              variant="outline"
              onClick={() => act('dismiss')}
              disabled={acting !== ''}
              title="Withdraw the waiting execution. The task is marked failed with what had landed; the agent is not asked to redraft."
              className="flex-1"
            >
              <Ban size={14} />
              {acting === 'dismiss' ? 'Dismissing…' : 'Dismiss'}
            </Button>
          </div>
          <ConfirmDialog
            open={confirmRetry}
            title="Retry an interrupted write?"
            message={`A restart interrupted this proposal's execution, so a prefix of its actions may already have landed${
              detail.waiting?.completed_actions ? ` (${detail.waiting.completed_actions} known complete)` : ''
            } and the one in flight may or may not have. Retrying resumes from the last action known to be complete, which could repeat the one in flight. It also retries every other unit waiting on ${
              detail.waiting?.dependencies[0] ?? 'llm'}, and any other interrupted proposal on it.`}
            confirmLabel="Retry anyway"
            cancelLabel="Keep waiting"
            onConfirm={() => {
              setConfirmRetry(false);
              void actRetry(detail.waiting?.dependencies[0] ?? 'llm', true);
            }}
            onCancel={() => setConfirmRetry(false)}
          />
        </div>
      ) : (
        <div className="shrink-0 border-t border-border/40 p-4">
          <div className="flex items-center gap-2">
            <StatusBadge status={detail.status} />
            {detail.simulated && <SimulatedBadge />}
            <DecidedByLabel decidedBy={detail.decided_by} />
            <ChainExhaustedMark p={detail} />
            {detail.decided_at && (
              <span className="text-[0.667rem] text-muted-foreground">
                decided <RelativeTime iso={detail.decided_at} />
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** The footer when the viewed item resolved elsewhere: say what happened,
 *  offer nothing — acting on a resolved item would only 409. */
function ResolvedNotice({ children }: { children: React.ReactNode }) {
  return (
    <div className="shrink-0 border-t border-border/40 p-4" data-testid="resolved-notice">
      <p className="text-[0.733rem] text-muted-foreground">{children}</p>
    </div>
  );
}

/* ── Dismissal detail pane ── */
function DismissalPane({ item, resolved, onDone, confirmDismissal, reopenDismissal, onBulkDismissSender }: {
  item: WorkItem; resolved?: boolean; onDone: () => void;
  confirmDismissal: Actions['confirmDismissal'];
  reopenDismissal: Actions['reopenDismissal'];
  onBulkDismissSender: (query: string) => void;
}) {
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [acting, setActing] = useState<'' | 'confirm' | 'reopen'>('');
  const audit = item.payload?.audit;

  const act = useCallback(async (kind: 'confirm' | 'reopen') => {
    setActing(kind); setError('');
    try {
      if (kind === 'confirm') await confirmDismissal(item.id);
      else await reopenDismissal(item.id, note.trim());
      onDone();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setActing('');
    }
  }, [item.id, note, confirmDismissal, reopenDismissal, onDone]);

  // Enter reopens (the note is what reopen consumes); confirm stays click-only.
  const handleNoteKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (acting !== '' || !note.trim()) return;
    act('reopen');
  }, [acting, note, act]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className="mb-1 flex items-center gap-2">
          <span className="cockpit-badge">no-action claim</span>
          <AuditChip item={item} />
          <RelativeTime iso={waitingSince(item)} />
          <MailDate iso={item.received_at} />
        </div>
        <p className="text-sm font-medium leading-snug text-foreground">{item.subject || '(no subject)'}</p>
        <div className="mt-0.5 flex items-center gap-2">
          <p className="text-[0.733rem] text-muted-foreground">{item.payload?.from}</p>
          {senderEmail(item.payload?.from) && (
            <button
              type="button"
              onClick={() => onBulkDismissSender(`from:${senderEmail(item.payload?.from)}`)}
              className="text-[0.667rem] text-muted-foreground underline decoration-dotted underline-offset-2 hover:text-foreground"
            >
              Bulk dismiss sender…
            </button>
          )}
        </div>

        <DetailHeading>Agent's rationale</DetailHeading>
        <p className="text-[0.8rem] leading-relaxed text-foreground/85">
          {item.payload?.dismissal_rationale || '(no rationale recorded)'}
        </p>

        {audit?.rationale && (
          <>
            <DetailHeading>Auditor ({audit.verdict}s{audit.operator_hold ? ' · operator hold' : ''})</DetailHeading>
            <p className="text-[0.8rem] leading-relaxed text-foreground/85">{audit.rationale}</p>
            <AuditChecks audit={audit} />
          </>
        )}

        {item.payload?.operator_note && (
          <>
            <DetailHeading>Your earlier reopen note</DetailHeading>
            <p className="border-l-2 border-primary/40 pl-2 text-[0.8rem] italic text-foreground/75">
              “{item.payload.operator_note}”
            </p>
          </>
        )}

        <DetailHeading>The email</DetailHeading>
        <EmailCard item={item} />
      </div>

      {resolved ? (
        <ResolvedNotice>
          Resolved while you were reading — the auditor confirmed this claim, or
          it was handled elsewhere. Nothing here awaits you; it stays on screen
          until you select something else.
        </ResolvedNotice>
      ) : (
      <div className="shrink-0 border-t border-border/40 p-4">
        {error && <p className="mb-2 text-[0.733rem] text-destructive">{error}</p>}
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Reopen note — what the agent should look at again (required to reopen)"
          rows={2}
          onKeyDown={handleNoteKeyDown}
          className="mb-2 w-full resize-none rounded-lg border border-border/60 bg-background px-2.5 py-2 text-xs text-foreground placeholder:text-muted-foreground/70 focus:outline-none focus:ring-1 focus:ring-primary/50"
        />
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            onClick={() => act('confirm')}
            disabled={acting !== ''}
            className="flex-1 border-green/30 bg-green/8 text-green hover:bg-green/12"
          >
            <Check size={14} />
            {acting === 'confirm' ? 'Confirming…' : 'Confirm dismissal'}
          </Button>
          <Button
            variant="outline"
            onClick={() => act('reopen')}
            disabled={acting !== '' || !note.trim()}
            className="flex-1 border-destructive/22 bg-destructive/8 text-destructive hover:bg-destructive/14"
          >
            <RotateCcw size={14} />
            {acting === 'reopen' ? 'Reopening…' : 'Reopen'}
          </Button>
        </div>
      </div>
      )}
    </div>
  );
}

/* ── Main view ── */
interface DecisionsViewProps {
  /** Select this ask on arrival — the operator was sent here from the run it
   *  blocks, so landing on an empty pane would lose what they came for. */
  initialItemId?: string | null;
  onInitialItemConsumed?: () => void;
  /** Open a task's card on the board. */
  onOpenTask?: (taskId: string) => void;
  /** Open the run that drafted a proposal, in chat. */
  onOpenSession?: (sessionKey: string) => void;
}

export function DecisionsView({
  initialItemId, onInitialItemConsumed, onOpenTask, onOpenSession,
}: DecisionsViewProps = {}) {
  const {
    proposals, waiting = [], dismissals, operatorItems, loading, error, refresh,
    confirmAllDismissals, getProposal, getGraphKnown, approve, reject, dismiss, retryWaiting,
    confirmDismissal, reopenDismissal, answerOperatorItem,
    history, historyHasMore, historyLoading, showHistory, processedItems = [],
    toggleHistory, loadMoreHistory,
  } = useDecisions();
  const [selected, setSelected] = useState<DecisionSelection>(null);
  const [confirmingAll, setConfirmingAll] = useState(false);
  const consumedRef = useRef<string | null>(null);
  const [bulkDismissOpen, setBulkDismissOpen] = useState(false);
  const [bulkDismissQuery, setBulkDismissQuery] = useState('');
  const openBulkDismiss = useCallback((query: string) => {
    setBulkDismissQuery(query);
    setBulkDismissOpen(true);
  }, []);

  // Arriving with an item to show: select it once it has loaded. Once only —
  // re-selecting on every refresh would move the pane out from under an
  // operator who has since clicked elsewhere (the no-displacement rule).
  useEffect(() => {
    if (!initialItemId || initialItemId === consumedRef.current) return;
    if (!operatorItems.some((i) => i.id === initialItemId)) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time sync from prop
    setSelected({ kind: 'operator_item', id: initialItemId });
    consumedRef.current = initialItemId;
    onInitialItemConsumed?.();
  }, [initialItemId, operatorItems, onInitialItemConsumed]);

  // A selected item can resolve out of the pending pools WITHOUT the operator:
  // the auditor auto-confirms a concurred dismissal, a chat lane concludes an
  // ask, a cancelled task withdraws its proposal. This used to evict the
  // selection and blank the pane mid-read — the no-displacement rule broken
  // from the inside (2026-08-15, the operator: "it's being kicked out of reviewing it
  // that is annoying"). Now the pane keeps the last-seen record, marks it
  // resolved, and selection only ever changes by the operator's own hand.
  const liveDismissal = selected?.kind === 'dismissal'
    ? dismissals.find((d) => d.id === selected.id) ?? null
    : null;
  const liveOperatorItem = selected?.kind === 'operator_item'
    ? operatorItems.find((i) => i.id === selected.id) ?? null
    : null;
  const [dismissalSnap, setDismissalSnap] = useState<WorkItem | null>(null);
  const [operatorItemSnap, setOperatorItemSnap] = useState<OperatorItem | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- snapshot of the live row, kept for after it resolves away
    if (liveDismissal) setDismissalSnap(liveDismissal);
  }, [liveDismissal]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- snapshot of the live row, kept for after it resolves away
    if (liveOperatorItem) setOperatorItemSnap(liveOperatorItem);
  }, [liveOperatorItem]);

  const selectedDismissal = liveDismissal
    ?? (selected?.kind === 'dismissal' && dismissalSnap?.id === selected.id
      ? dismissalSnap : null);
  const selectedOperatorItem = liveOperatorItem
    ?? (selected?.kind === 'operator_item' && operatorItemSnap?.id === selected.id
      ? operatorItemSnap : null);
  // Still selected but no longer in the live pool = resolved elsewhere.
  const dismissalResolved = selectedDismissal != null && liveDismissal == null;
  const operatorItemResolved = selectedOperatorItem != null && liveOperatorItem == null;
  // A proposal that left BOTH pending and history was decided out from under
  // the operator (e.g. task cancel → WITHDRAWN); the pane refetches and shows
  // the decided record read-only instead of stale action buttons.
  const proposalPendingGone = selected?.kind === 'proposal'
    && ![...proposals, ...waiting, ...history].some((p) => p.id === selected.id);

  const pending = proposals.length + dismissals.length + operatorItems.length;

  // An action resolves LATE — the rpc plus a full decisions.list refresh takes
  // seconds — and by then the operator has usually clicked the next item. A
  // bare setSelected(null) yanks that one out from under them (the
  // no-displacement rule, 2026-08-16, the operator). Close the pane only if the thing
  // that was acted on is still the thing on screen.
  const clearIfStill = useCallback((kind: string, id: string) => {
    setSelected((s) => (s?.kind === kind && s.id === id ? null : s));
  }, []);

  return (
    <>
    {/* The list/detail boundary is draggable now, so the side-by-side test can no
        longer be a container query — ListDetailSplit measures it and renders the
        plain stacked column below the breakpoint, exactly as this did before. */}
    <ListDetailSplit
      id="cc-decisions"
      aside={<>
        <div className="flex items-center gap-2 border-b border-border/40 px-4 py-3">
          <Inbox size={14} className="text-primary" />
          <span className="text-[0.8rem] font-semibold uppercase tracking-[0.14em] text-foreground">Decisions</span>
          <span className="cockpit-badge tabular-nums">{pending} pending</span>
          <button
            type="button"
            onClick={toggleHistory}
            aria-pressed={showHistory}
            aria-label={showHistory ? 'Hide decision history' : 'Show decision history'}
            title={showHistory ? 'Hide decision history' : 'Show decision history'}
            data-active={showHistory ? 'true' : 'false'}
            className="ml-auto text-muted-foreground transition-colors hover:text-foreground data-[active=true]:text-primary"
          >
            <History size={13} />
          </button>
          <button
            onClick={() => refresh()}
            title="Refresh"
            aria-label="Refresh decisions"
            className="text-muted-foreground transition-colors hover:text-foreground"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto">
          {error && <p className="px-4 py-2 text-[0.733rem] text-destructive">{error}</p>}

          <SectionLabel
            count={proposals.length}
            oldest={oldestAge(proposals.map((p) => p.created_at))}
          >Proposals</SectionLabel>
          {proposals.length === 0 && !loading && (
            <p className="px-4 py-2 text-[0.733rem] text-muted-foreground">No proposals awaiting review.</p>
          )}
          {proposals.map((p) => (
            <ProposalRowItem
              key={p.id}
              p={p}
              active={selected?.kind === 'proposal' && selected.id === p.id}
              onSelect={() => setSelected({ kind: 'proposal', id: p.id })}
            />
          ))}

          {waiting.length > 0 && (
            <>
              {/* Approved, and waiting on the world: not in the "pending" count
                  above — the decision is made. */}
              <SectionLabel
                count={waiting.length}
                oldest={oldestAge(waiting.map((p) => p.created_at))}
              >Waiting</SectionLabel>
              {waiting.map((p) => (
                <WaitingRowItem
                  key={p.id}
                  p={p}
                  active={selected?.kind === 'proposal' && selected.id === p.id}
                  onSelect={() => setSelected({ kind: 'proposal', id: p.id })}
                />
              ))}
            </>
          )}

          {operatorItems.length > 0 && (
            <>
              <SectionLabel
                count={operatorItems.length}
                oldest={oldestAge(operatorItems.map((i) => i.created_at))}
              >Agent asks</SectionLabel>
              {operatorItems.map((i) => (
                <OperatorItemRowItem
                  key={i.id}
                  item={i}
                  active={selected?.kind === 'operator_item' && selected.id === i.id}
                  onSelect={() => setSelected({ kind: 'operator_item', id: i.id })}
                />
              ))}
            </>
          )}

          <div className="flex items-center">
            <SectionLabel
              count={dismissals.length}
              oldest={oldestAge(dismissals.map((d) => waitingSince(d)))}
            >Dismissals</SectionLabel>
            <button
              onClick={() => openBulkDismiss('')}
              className="ml-auto mr-2 mt-2.5 text-[0.667rem] uppercase tracking-[0.08em] text-muted-foreground transition-colors hover:text-foreground"
            >
              Bulk dismiss…
            </button>
            {dismissals.length > 1 && (
              <button
                onClick={async () => {
                  setConfirmingAll(true);
                  try {
                    await confirmAllDismissals();
                    // The operator's own action — close the pane like any
                    // other decision, don't leave a "resolved elsewhere" note.
                    setSelected((s) => (s?.kind === 'dismissal' ? null : s));
                  } finally { setConfirmingAll(false); }
                }}
                disabled={confirmingAll}
                className="ml-auto mr-4 mt-2.5 text-[0.667rem] uppercase tracking-[0.08em] text-muted-foreground transition-colors hover:text-foreground disabled:opacity-50"
              >
                {confirmingAll ? 'Confirming…' : 'Confirm all'}
              </button>
            )}
          </div>
          {dismissals.length === 0 && !loading && (
            <p className="px-4 py-2 text-[0.733rem] text-muted-foreground">No no-action claims to review.</p>
          )}
          {dismissals.map((d) => (
            <DismissalRowItem
              key={d.id}
              d={d}
              active={selected?.kind === 'dismissal' && selected.id === d.id}
              onSelect={() => setSelected({ kind: 'dismissal', id: d.id })}
            />
          ))}

          {pending === 0 && !loading && (
            <div className="px-4 py-10 text-center">
              <div className="cockpit-badge mx-auto w-fit">Inbox clear</div>
              <p className="mt-3 text-sm text-muted-foreground">Nothing awaits your review.</p>
            </div>
          )}

          {showHistory && (
            <>
              <SectionLabel count={history.length + processedItems.length}>History</SectionLabel>
              {history.length === 0 && processedItems.length === 0 && !historyLoading && (
                <p className="px-4 py-2 text-[0.733rem] text-muted-foreground">No decided proposals yet.</p>
              )}
              {history.map((p) => (
                <HistoryRowItem
                  key={p.id}
                  p={p}
                  active={selected?.kind === 'proposal' && selected.id === p.id}
                  onSelect={() => setSelected({ kind: 'proposal', id: p.id })}
                />
              ))}
              {processedItems.map((item) => (
                <ProcessedRowItem key={item.id} item={item} />
              ))}
              {historyHasMore && (
                <div className="px-4 py-2">
                  <button
                    onClick={loadMoreHistory}
                    disabled={historyLoading}
                    className="w-full rounded-md border border-border/40 py-1.5 text-[0.667rem] uppercase tracking-[0.08em] text-muted-foreground transition-colors hover:text-foreground disabled:opacity-50"
                  >
                    {historyLoading ? 'Loading…' : 'Load more'}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </>}
    >
      <section className="min-w-0 flex-1 min-h-0">
        {/* `key` is load-bearing on all three: each pane holds per-item local
            state (`acting`, the feedback/answer draft) and none of it belongs
            to the NEXT item. Unkeyed, React reuses the instance across an id
            change and the previous item's in-flight `acting` leaves the new
            item's buttons reading "Sending…" and disabled — an action the
            operator never took, on a record it never applied to. */}
        {selected?.kind === 'proposal' && (
          <ProposalPane
            key={selected.id}
            id={selected.id}
            pendingGone={proposalPendingGone}
            onDone={() => clearIfStill('proposal', selected.id)}
            onOpenSession={onOpenSession}
            getProposal={getProposal}
            getGraphKnown={getGraphKnown}
            approve={approve}
            reject={reject}
            dismiss={dismiss}
            retryWaiting={retryWaiting}
          />
        )}
        {selectedDismissal && (
          <DismissalPane
            key={selectedDismissal.id}
            item={selectedDismissal}
            resolved={dismissalResolved}
            onDone={() => clearIfStill('dismissal', selectedDismissal.id)}
            confirmDismissal={confirmDismissal}
            reopenDismissal={reopenDismissal}
            onBulkDismissSender={openBulkDismiss}
          />
        )}
        {selectedOperatorItem && (
          <OperatorItemPane
            key={selectedOperatorItem.id}
            item={selectedOperatorItem}
            resolved={operatorItemResolved}
            onDone={() => clearIfStill('operator_item', selectedOperatorItem.id)}
            onOpenTask={onOpenTask}
            onOpenSession={onOpenSession}
            answerOperatorItem={answerOperatorItem}
          />
        )}
        {!selected && (
          <div className="flex h-full items-center justify-center">
            <p className="text-xs text-muted-foreground">Select an item to review its full record.</p>
          </div>
        )}
      </section>
    </ListDetailSplit>
      <BulkDismissDialog
        open={bulkDismissOpen}
        onOpenChange={setBulkDismissOpen}
        initialQuery={bulkDismissQuery}
        // Silent — refreshing the list must never move what the operator is
        // currently reading elsewhere in this view (no-displacement rule).
        onDismissed={() => refresh({ silent: true })}
      />
    </>
  );
}
