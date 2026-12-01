/**
 * The Decisions Inbox renders the aging chip on rows that have actually been
 * waiting, and on nothing else. `useDecisions` is mocked at the hook seam so
 * the test drives the projection directly.
 */
import { useState } from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const state = {
  proposals: [] as unknown[],
  waiting: [] as unknown[],
  dismissals: [] as unknown[],
  operatorItems: [] as unknown[],
  detail: {} as Record<string, unknown>,
  // What `getGraphKnown` answers: resolve with `graphKnown`, or reject with
  // `graphKnownError` when set. The spy counts requests.
  graphKnown: { proposal_id: 'p1', episodes: [] } as unknown,
  graphKnownError: '',
  getGraphKnown: vi.fn<(id: string) => unknown>(() => undefined),
  dismiss: vi.fn(() => Promise.resolve()),
  retryWaiting: vi.fn(() => Promise.resolve({ probe: 'up', driven: { sessions: 0, proposals: 1, tasks: 0, work_items: 0, ingest_jobs: 0 } })),
  reject: vi.fn(() => Promise.resolve()),
  approve: vi.fn(() => Promise.resolve()),
  answerOperatorItem: vi.fn(() => Promise.resolve()),
  reopenDismissal: vi.fn(() => Promise.resolve()),
  // History rows: fixture data a test populates directly. Visibility is
  // driven by real local state below (`useState`), same as the real hook —
  // otherwise clicking the toggle in a test would have nothing to re-render.
  history: [] as unknown[],
  historyHasMore: false,
  historyLoading: false,
  toggleHistory: vi.fn(),
  loadMoreHistory: vi.fn(() => Promise.resolve()),
};

vi.mock('./useDecisions', () => {
  // getProposal must keep ONE identity across renders, same as the real
  // useCallback-memoized hook — a fresh arrow function here re-triggers
  // ProposalPane's `useEffect(..., [id, getProposal])` on every keystroke,
  // which resets its feedback state and unmounts the textarea mid-type.
  const getProposal = () => Promise.resolve(state.detail);
  const getGraphKnown = (id: string) => {
    void state.getGraphKnown(id);
    return state.graphKnownError
      ? Promise.reject(new Error(state.graphKnownError))
      : Promise.resolve(state.graphKnown);
  };
  return {
    useDecisions: () => {
      const [showHistory, setShowHistory] = useState(false);
      return {
        ...state,
        showHistory,
        loading: false,
        error: '',
        refresh: () => {},
        getProposal,
        getGraphKnown,
        approve: state.approve,
        reject: state.reject,
        dismiss: state.dismiss,
        retryWaiting: state.retryWaiting,
        confirmDismissal: () => Promise.resolve(),
        confirmAllDismissals: () => Promise.resolve(),
        reopenDismissal: state.reopenDismissal,
        answerOperatorItem: state.answerOperatorItem,
        toggleHistory: () => {
          state.toggleHistory();
          setShowHistory((v) => !v);
        },
        loadMoreHistory: state.loadMoreHistory,
      };
    },
  };
});

const { DecisionsView } = await import('./DecisionsView');

const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();

beforeEach(() => {
  state.proposals = [];
  state.waiting = [];
  state.dismissals = [];
  state.operatorItems = [];
  state.detail = {};
  state.graphKnown = { proposal_id: 'p1', episodes: [] };
  state.graphKnownError = '';
  state.getGraphKnown = vi.fn<(id: string) => unknown>(() => undefined);
  state.dismiss = vi.fn(() => Promise.resolve());
  state.retryWaiting = vi.fn(() => Promise.resolve({ probe: 'up', driven: { sessions: 0, proposals: 1, tasks: 0, work_items: 0, ingest_jobs: 0 } }));
  state.reject = vi.fn(() => Promise.resolve());
  state.approve = vi.fn(() => Promise.resolve());
  state.answerOperatorItem = vi.fn(() => Promise.resolve());
  state.reopenDismissal = vi.fn(() => Promise.resolve());
  state.history = [];
  state.historyHasMore = false;
  state.historyLoading = false;
  state.toggleHistory = vi.fn();
  state.loadMoreHistory = vi.fn(() => Promise.resolve());
});

describe('DecisionsView aging chips', () => {
  it('marks a four-day-old proposal as stale and names it in the section label', () => {
    state.proposals = [
      { id: 'p1', agent_id: 'jira-expert', intent: 'Create JIRA-9', created_at: hoursAgo(96) },
    ];
    render(<DecisionsView />);

    const chip = screen.getByTestId('decision-age-chip');
    expect(chip).toHaveAttribute('data-level', 'stale');
    expect(chip).toHaveTextContent('4d');
    expect(screen.getByTestId('decision-section-oldest')).toHaveTextContent('oldest: 4d');
  });

  it('ages a dismissal from when it was PARKED, not from its enrolment or the mail date', async () => {
    // A backlog row enrolled eight days ago, from a year-old mail, parked ten
    // minutes ago: it has waited on the operator for ten minutes.
    state.dismissals = [
      {
        id: 'd1', subject: 'Listing approved', enrolled_at: hoursAgo(8 * 24),
        parked_at: hoursAgo(1 / 6), received_at: '2025-09-30T22:34:38Z',
        payload: { from: 'Shop <help@example.com>' },
      },
    ];
    render(<DecisionsView />);

    expect(screen.queryByTestId('decision-age-chip')).not.toBeInTheDocument();
    expect(screen.queryByTestId('decision-section-oldest')).not.toBeInTheDocument();
    expect(screen.getByText('10m ago')).toBeInTheDocument();

    // The detail pane names the mail's own date as context beside the wait.
    await userEvent.click(screen.getByText('Listing approved'));
    expect(await screen.findByText(/^mail from /)).toHaveTextContent('2025');
  });

  it('falls back to enrolled_at for a dismissal an older backend sent without parked_at', () => {
    state.dismissals = [
      { id: 'd1', subject: 'Listing approved', enrolled_at: hoursAgo(96) },
    ];
    render(<DecisionsView />);

    expect(screen.getByTestId('decision-age-chip')).toHaveTextContent('4d');
    expect(screen.getByTestId('decision-section-oldest')).toHaveTextContent('oldest: 4d');
  });

  it('shows NO chip for a ten-minute-old proposal', () => {
    state.proposals = [
      { id: 'p1', agent_id: 'jira-expert', intent: 'Create JIRA-9', created_at: hoursAgo(1 / 6) },
    ];
    render(<DecisionsView />);

    expect(screen.queryByTestId('decision-age-chip')).not.toBeInTheDocument();
    expect(screen.queryByTestId('decision-section-oldest')).not.toBeInTheDocument();
  });

  it('ages an agent ask too — a question nobody answered is a blocked agent', () => {
    state.operatorItems = [
      {
        id: 'i1', agent_id: 'coach', kind: 'question', body: 'Which board?',
        created_at: hoursAgo(30),
      },
    ];
    render(<DecisionsView />);

    const chip = screen.getByTestId('decision-age-chip');
    expect(chip).toHaveAttribute('data-level', 'aging');
  });
});


describe('DecisionsView operator item pane', () => {
  it('lets the operator answer a discussion-linked question here too', async () => {
    // The lane agent can fail to conclude (it did, live, with a charter-v2 EA):
    // a disabled box left the operator with no way to deliver the answer at all.
    state.operatorItems = [
      {
        id: 'i1', agent_id: 'ea', kind: 'question', body: 'Which board?',
        created_at: hoursAgo(1), discussion_session_id: 'sess_lane',
      },
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Which board?'));

    const box = await screen.findByPlaceholderText(/Answer here/);
    expect(box).not.toBeDisabled();
    // …and the lane context stays, so answering here is not mistaken for the
    // only route.
    expect(screen.getByText(/opened a discussion for this/)).toBeInTheDocument();
  });
});


/**
 * The reviewer's pane says what it is looking at. `kind` reaches it over an
 * untyped RPC payload, so the backend wire-shape test is the primary guard —
 * this one holds the rendering rule that consumes it.
 */
describe('DecisionsView proposal pane', () => {
  const openProposal = async () => {
    state.proposals = [
      { id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', created_at: hoursAgo(1) },
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Record it'));
  };

  it('calls the source a document when the work item says so', async () => {
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
      source_emails: [{ id: 'wi1', subject: 'Platform decision', kind: 'document' }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText(/Source document/)).toBeInTheDocument());
    expect(screen.queryByText(/Source email/)).not.toBeInTheDocument();
  });

  it('still says email for an unset kind — the column default', async () => {
    state.detail = {
      id: 'p1', agent_id: 'inbox-triage', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
      source_emails: [{ id: 'wi1', subject: 'Deadline' }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText(/Source email/)).toBeInTheDocument());
  });

  it('renders the agent stated confidence as a badge', async () => {
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
      confidence: { level: 'low', rationale: 'the relationship is inferred' },
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('low confidence')).toBeInTheDocument());
    expect(screen.getByText('the relationship is inferred')).toBeInTheDocument();
  });

  it('names the partition a private episode is FOR when it is not the drafter', async () => {
    // The EA recording a teammate's doctrine: the badge must show where it
    // lands, or the operator approves "private" believing it means the EA's own.
    state.detail = {
      id: 'p1', agent_id: 'ea', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [{ capability: 'graph.add_episode', arguments: {
        name: 'Editor policy', episode_body: 'Standard pass on all drafts.',
        scope: 'private', for_agent: 'editor',
      } }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('scope: private → editor')).toBeInTheDocument());
    expect(screen.queryByText('other arguments')).not.toBeInTheDocument();
  });

  it('badges an irreversible action and an acknowledgement class from the server fields only', async () => {
    // Server shape (tests/test_overrides_wire.py): the registry's word per action.
    state.detail = {
      id: 'p1', agent_id: 'ea', intent: 'Send it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [
        { capability: 'mail.send', arguments: {}, reversibility: 'irreversible',
          requires_acknowledgement: true },
        { capability: 'jira.add_comment', arguments: {}, reversibility: 'reversible',
          requires_acknowledgement: false },
        { capability: 'mystery.write', arguments: {}, reversibility: null,
          requires_acknowledgement: null },
      ],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('irreversible')).toBeInTheDocument());
    expect(screen.getAllByText('irreversible')).toHaveLength(1);
    // A tone the badge's own style does not override: a text colour class loses to it,
    // and the rehearsal saw "irreversible" render like every other pill.
    expect(screen.getByText('irreversible')).toHaveAttribute('data-tone', 'danger');
    expect(screen.getAllByText('acknowledgement class')).toHaveLength(1);
  });

  it('shows no mark when the server sent none, whatever the agent claimed', async () => {
    state.detail = {
      id: 'p1', agent_id: 'ea', intent: 'Send it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      // No server fields: the cockpit builds no mark of its own.
      actions: [{ capability: 'mail.send', arguments: {}, claimed: 'irreversible' }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('mail.send')).toBeInTheDocument());
    expect(screen.queryByText('irreversible')).not.toBeInTheDocument();
    expect(screen.queryByText('acknowledgement class')).not.toBeInTheDocument();
  });

  it('renders a mail.create_rule proposal with its description, queued count and a sample', async () => {
    state.detail = {
      id: 'p1', agent_id: 'inbox-triage', intent: 'Auto-dismiss newsletter noise', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [{ capability: 'mail.create_rule@v1', arguments: {
        criteria: { from_domain: 'newsletters.example.com' },
        exceptions: {},
        description: 'dismisses mail from newsletters.example.com',
        reason: 'recurring low-value noise',
        apply_to_queued: true,
        queued_matches: 5,
        samples: [{ from: 'digest@newsletters.example.com', subject: 'This week', date: '2026-09-20' }],
      } }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('dismisses mail from newsletters.example.com')).toBeInTheDocument());
    expect(screen.getByText(/queued matches now:/).closest('p')).toHaveTextContent('queued matches now: 5 — will be dismissed on approval');
    expect(screen.getByText(/This week/)).toBeInTheDocument();
  });

  it('renders an mcp.server_register proposal with its URL and transport in full', async () => {
    state.detail = {
      id: 'p1', agent_id: 'mcp-manager', intent: 'Register the notes search server', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [{ capability: 'mcp.server_register@v1', arguments: {
        server_id: 'notes-search', display_name: 'Notes search',
        description: 'Searches the team notes', url: 'http://notes.example.com:8000/mcp', transport: 'http',
      } }],
    };
    await openProposal();
    await waitFor(() => expect(screen.getByText('http://notes.example.com:8000/mcp')).toBeInTheDocument());
    expect(screen.getByText('http')).toBeInTheDocument();
    expect(screen.getByText('(notes-search)').closest('p')).toHaveTextContent('name: Notes search(notes-search)');
    expect(screen.getByText('Searches the team notes')).toBeInTheDocument();
  });

  it('shows no badge when the agent stated none — absent is not low', async () => {
    state.detail = {
      id: 'p1', agent_id: 'inbox-triage', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    await openProposal();
    // 'Evidence' is unconditional in the pane — proof the pane loaded at all.
    await waitFor(() => expect(screen.getByText('Evidence')).toBeInTheDocument());
    expect(screen.queryByText(/confidence$/)).not.toBeInTheDocument();
  });

  it('offers Dismiss enabled with an empty feedback box, and calls dismiss with the id', async () => {
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    await openProposal();

    const dismissButton = await screen.findByRole('button', { name: /Dismiss/ });
    // Unlike Reject, no feedback text is required.
    expect(dismissButton).not.toBeDisabled();

    await userEvent.click(dismissButton);
    expect(state.dismiss).toHaveBeenCalledWith('p1', '');
  });

  it('Enter in the feedback box rejects (not approves) once text is typed; Shift+Enter does not', async () => {
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    await openProposal();

    const box = await screen.findByPlaceholderText(/Rejection feedback/);
    await userEvent.type(box, 'not right{Shift>}{Enter}{/Shift}');
    expect(state.reject).not.toHaveBeenCalled();
    expect(state.approve).not.toHaveBeenCalled();

    await userEvent.type(box, '{Enter}');
    expect(state.reject).toHaveBeenCalledWith('p1', 'not right');
    expect(state.approve).not.toHaveBeenCalled();
  });

  it('Enter in the empty feedback box is a no-op', async () => {
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    await openProposal();

    const box = await screen.findByPlaceholderText(/Rejection feedback/);
    await userEvent.type(box, '{Enter}');
    expect(state.reject).not.toHaveBeenCalled();
  });
});

describe('DecisionsView operator item Enter-to-submit', () => {
  it('Enter sends the answer once text is typed; Shift+Enter inserts a newline instead', async () => {
    state.operatorItems = [
      { id: 'i1', agent_id: 'ea', kind: 'question', body: 'Which board?', created_at: hoursAgo(1) },
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Which board?'));

    const box = await screen.findByPlaceholderText(/Your answer/);
    await userEvent.type(box, 'CS board{Shift>}{Enter}{/Shift}');
    expect(state.answerOperatorItem).not.toHaveBeenCalled();

    await userEvent.type(box, '{Enter}');
    expect(state.answerOperatorItem).toHaveBeenCalledWith('i1', 'CS board');
  });
});

describe('DecisionsView dismissal Enter-to-submit', () => {
  it('Enter reopens once a note is typed; empty note is a no-op', async () => {
    state.dismissals = [
      { id: 'd1', subject: 'Newsletter', enrolled_at: hoursAgo(1) },
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Newsletter'));

    const box = await screen.findByPlaceholderText(/Reopen note/);
    await userEvent.type(box, '{Enter}');
    expect(state.reopenDismissal).not.toHaveBeenCalled();

    await userEvent.type(box, 'check this again');
    await userEvent.type(box, '{Enter}');
    expect(state.reopenDismissal).toHaveBeenCalledWith('d1', 'check this again');
  });
});

/**
 * A decision in flight belongs to the item it was made on and to nothing else.
 * Both halves were broken until 2026-08-16: the panes hold per-item `acting`
 * state and were unkeyed, so the previous item's in-flight action left the NEXT
 * item's buttons disabled and reading "Sending…"; and the late `onDone` cleared
 * whatever was selected by the time the rpc returned, evicting the operator
 * from a record they had since opened.
 */
describe('DecisionsView — one item acting never touches another', () => {
  it('a pending reject on one proposal leaves the next one fully actionable, and does not clear it', async () => {
    let settle: () => void = () => {};
    state.reject = vi.fn(() => new Promise<void>((res) => { settle = res; }));
    state.proposals = [
      { id: 'p1', agent_id: 'inbox-triage', intent: 'First', created_at: hoursAgo(1) },
      { id: 'p2', agent_id: 'inbox-triage', intent: 'Second', created_at: hoursAgo(1) },
    ];
    state.detail = {
      id: 'p1', agent_id: 'inbox-triage', intent: 'First', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    render(<DecisionsView />);

    await userEvent.click(screen.getByText('First'));
    await userEvent.type(await screen.findByPlaceholderText(/Rejection feedback/), 'no');
    await userEvent.click(screen.getByRole('button', { name: /Reject/ }));
    expect(state.reject).toHaveBeenCalledWith('p1', 'no');

    // Move on while p1's reject is still in flight.
    await userEvent.click(screen.getByText('Second'));
    const reject = await screen.findByRole('button', { name: /Reject/ });
    expect(reject).toHaveTextContent('Reject');   // not "Sending…"
    expect(screen.getByRole('button', { name: /Approve/ })).not.toBeDisabled();

    settle();
    // p1's action resolving must not blank the pane p2 is showing.
    await waitFor(() => expect(screen.getByText('Evidence')).toBeInTheDocument());
    expect(screen.queryByText(/Select an item to review/)).not.toBeInTheDocument();
  });

  it('closes the pane when the acted-on proposal leaves pending before the rpc returns', async () => {
    // The rpc never resolves — a timeout stand-in. The decision has still
    // landed server-side, so the list refresh drops p1 from pending.
    state.reject = vi.fn(() => new Promise<void>(() => {}));
    state.proposals = [
      { id: 'p1', agent_id: 'inbox-triage', intent: 'First', created_at: hoursAgo(1) },
    ];
    state.detail = {
      id: 'p1', agent_id: 'inbox-triage', intent: 'First', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [], evidence: [],
    };
    const { rerender } = render(<DecisionsView />);
    await userEvent.click(screen.getByText('First'));
    await userEvent.type(await screen.findByPlaceholderText(/Rejection feedback/), 'no');
    await userEvent.click(screen.getByRole('button', { name: /Reject/ }));
    expect(state.reject).toHaveBeenCalledWith('p1', 'no');

    state.proposals = [];
    rerender(<DecisionsView />);
    await waitFor(() => expect(screen.getByText(/Select an item to review/)).toBeInTheDocument());
  });

  it('does the same for agent asks', async () => {
    let settle: () => void = () => {};
    state.answerOperatorItem = vi.fn(() => new Promise<void>((res) => { settle = res; }));
    state.operatorItems = [
      { id: 'o1', agent_id: 'inbox-triage', kind: 'question', body: 'Ask one', created_at: hoursAgo(1) },
      { id: 'o2', agent_id: 'inbox-triage', kind: 'question', body: 'Ask two', created_at: hoursAgo(1) },
    ];
    render(<DecisionsView />);

    await userEvent.click(screen.getByText('Ask one'));
    await userEvent.type(screen.getByPlaceholderText(/Your answer/), 'yes');
    await userEvent.click(screen.getByRole('button', { name: /Send answer/ }));
    expect(state.answerOperatorItem).toHaveBeenCalledWith('o1', 'yes');

    await userEvent.click(screen.getByText('Ask two'));
    // Fresh pane: the draft is o1's and must not follow, so the button is
    // disabled on an EMPTY box — never on someone else's action in flight.
    expect(screen.getByPlaceholderText(/Your answer/)).toHaveValue('');
    expect(screen.getByRole('button', { name: /Send answer/ })).toHaveTextContent('Send answer');

    settle();
    await waitFor(() => expect(screen.getAllByText('Ask two').length).toBeGreaterThan(1));
    expect(screen.queryByText(/Select an item to review/)).not.toBeInTheDocument();
  });
});

describe('DecisionsView history', () => {
  it('is hidden by default — no History rows and no fetch', () => {
    state.history = [
      { id: 'h1', agent_id: 'ea', intent: 'reply to thread', status: 'EXECUTED', decided_at: hoursAgo(2) },
    ];
    render(<DecisionsView />);
    expect(screen.queryByTestId('history-row')).not.toBeInTheDocument();
    expect(screen.queryByText('reply to thread')).not.toBeInTheDocument();
  });

  it('toggling the History button shows decided rows', async () => {
    state.history = [
      { id: 'h1', agent_id: 'ea', intent: 'reply to thread', status: 'EXECUTED', decided_at: hoursAgo(2) },
      { id: 'h2', agent_id: 'jira-expert', intent: 'Create JIRA-9', status: 'REJECTED', decided_at: hoursAgo(5) },
    ];
    render(<DecisionsView />);

    await userEvent.click(screen.getByLabelText('Show decision history'));

    expect(state.toggleHistory).toHaveBeenCalled();
    expect(screen.getAllByTestId('history-row')).toHaveLength(2);
    expect(screen.getByText('reply to thread')).toBeInTheDocument();
    expect(screen.getByText('EXECUTED')).toBeInTheDocument();
    expect(screen.getByText('REJECTED')).toBeInTheDocument();
  });

  it('Load more calls loadMoreHistory when there is another page', async () => {
    state.history = [
      { id: 'h1', agent_id: 'ea', intent: 'reply to thread', status: 'EXECUTED', decided_at: hoursAgo(2) },
    ];
    state.historyHasMore = true;
    render(<DecisionsView />);

    await userEvent.click(screen.getByLabelText('Show decision history'));
    await userEvent.click(screen.getByText('Load more'));

    expect(state.loadMoreHistory).toHaveBeenCalled();
  });

  it('a history row offers no approve/reject/dismiss affordance', async () => {
    state.history = [
      { id: 'h1', agent_id: 'ea', intent: 'reply to thread', status: 'EXECUTED', decided_at: hoursAgo(2) },
    ];
    state.detail = {
      id: 'h1', agent_id: 'ea', intent: 'reply to thread', status: 'EXECUTED',
      created_at: hoursAgo(3), decided_at: hoursAgo(2), actions: [], evidence: [],
    };
    render(<DecisionsView />);

    await userEvent.click(screen.getByLabelText('Show decision history'));
    await userEvent.click(screen.getByText('reply to thread'));

    await waitFor(() => expect(screen.getAllByText('EXECUTED').length).toBeGreaterThan(0));
    expect(screen.queryByRole('button', { name: /^Approve$/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Reject$/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Dismiss$/ })).not.toBeInTheDocument();
  });
});

describe('DecisionsView Jira issue cards', () => {
  const openProposal = async () => {
    state.proposals = [{ id: 'p1', agent_id: 'jira-expert', intent: 'Sweep', created_at: hoursAgo(1) }];
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Sweep'));
  };
  const link = {
    capability: 'jira.link_issues@v1',
    target_ref: { system: 'jira', id: 'TASKS-48' },
    arguments: { from_key: 'TASKS-48', to_key: 'TASKS-50', link_type: 'Duplicate' },
  };

  it('names both issues of a link by summary, with status and a live-failure note', async () => {
    state.detail = {
      id: 'p1', agent_id: 'jira-expert', intent: 'Sweep', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), actions: [link], evidence: [],
      jira_issues: {
        'TASKS-48': { summary: 'MyIDCare alert (dup)', status: 'To Do', url: 'https://example.atlassian.net/browse/TASKS-48', description: 'the body' },
        'TASKS-50': { error: '401 Unauthorized' },
      },
    };
    await openProposal();
    await waitFor(() => expect(screen.getAllByTestId('jira-issue-card')).toHaveLength(2));
    expect(screen.getByText('MyIDCare alert (dup)')).toBeInTheDocument();
    expect(screen.getByText('To Do')).toBeInTheDocument();
    expect(screen.getByText(/live issue unavailable: 401/)).toBeInTheDocument();
    expect(screen.getByTitle('Open in Jira')).toHaveAttribute('href', 'https://example.atlassian.net/browse/TASKS-48');

    expect(screen.queryByText(/the body/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByText('MyIDCare alert (dup)'));
    expect(screen.getByText(/the body/)).toBeInTheDocument();
  });

  it('shows a day plan as a ranked list of issues by summary, each with its reason', async () => {
    state.detail = {
      id: 'p1', agent_id: 'ea', intent: 'Sweep', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [
        {
          capability: 'plan.record_day@v1',
          target_ref: { system: 'central_command', id: 'day_plan:2026-08-03' },
          arguments: {
            date: '2026-08-03',
            items: [
              { issue_key: 'TASKS-83', reason: 'must start; no block fits today' },
              { issue_key: 'TASKS-132', reason: 'fits the 16:00 slot' },
            ],
          },
        },
        {
          capability: 'calendar.create_event@v1',
          target_ref: { system: 'calendar', id: 'primary' },
          arguments: { title: 'block', plan: { kind: 'work_block', issue_key: 'TASKS-132', date: '2026-08-03' } },
        },
      ],
      jira_issues: {
        'TASKS-83': { summary: 'Fix the coolant leak', status: 'To Do' },
        'TASKS-132': { summary: 'Replace the headlight', status: 'To Do' },
      },
    };
    await openProposal();
    await waitFor(() => expect(screen.getAllByTestId('plan-entry')).toHaveLength(2));
    const [first, second] = screen.getAllByTestId('plan-entry');
    expect(first).toHaveTextContent('1.');
    expect(first).toHaveTextContent('TASKS-83');
    expect(first).toHaveTextContent('Fix the coolant leak');
    expect(first).toHaveTextContent('must start; no block fits today');
    expect(second).toHaveTextContent('Replace the headlight');
    // Two in the plan, one on the work block: the block names its issue too.
    expect(screen.getAllByTestId('jira-issue-card')).toHaveLength(3);
    // The plan is a list now, not an argument dump.
    expect(screen.queryByText(/"items"/)).not.toBeInTheDocument();
  });

  it('shows an evening review by issue with the reported outcome, and raw JSON for a malformed list', async () => {
    state.detail = {
      id: 'p1', agent_id: 'ea', intent: 'Sweep', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(1), evidence: [],
      actions: [
        {
          capability: 'plan.record_review@v1',
          target_ref: { system: 'central_command', id: 'day_plan:2026-08-03' },
          arguments: {
            date: '2026-08-03',
            outcomes: [{ issue_key: 'TASKS-83', done: false, actual_hours: 1.5, note: 'parts on order' }],
          },
        },
        { capability: 'plan.record_day@v1', arguments: { date: '2026-08-03', items: 'oops' } },
      ],
      jira_issues: { 'TASKS-83': { summary: 'Fix the coolant leak', status: 'In Progress' } },
    };
    await openProposal();
    await waitFor(() => expect(screen.getAllByTestId('plan-entry')).toHaveLength(1));
    const entry = screen.getByTestId('plan-entry');
    expect(entry).toHaveTextContent('Fix the coolant leak');
    expect(entry).toHaveTextContent('not done');
    expect(entry).toHaveTextContent('1.5h actual');
    expect(entry).toHaveTextContent('parts on order');
    expect(screen.getByText(/"items": "oops"/)).toBeInTheDocument();
  });

  it('flags an issue Jira updated after the proposal was drafted', async () => {
    state.detail = {
      id: 'p1', agent_id: 'jira-expert', intent: 'Sweep', status: 'AWAITING_HUMAN',
      created_at: hoursAgo(2), actions: [link], evidence: [],
      jira_issues: {
        'TASKS-48': { summary: 'a', status: 'Done', updated: hoursAgo(1) },
        'TASKS-50': { summary: 'b', status: 'To Do', updated: hoursAgo(3) },
      },
    };
    await openProposal();
    await waitFor(() => expect(screen.getAllByText('changed since proposed')).toHaveLength(1));
  });
});

describe('DecisionsView says which gate decided', () => {
  // Shapes mirror tests/test_overrides_wire.py, which pins them from the backend.
  const hist = (id: string, decided_by: unknown) => ({
    id, agent_id: 'ea', intent: `intent ${id}`, status: 'EXECUTED',
    decided_at: hoursAgo(2), decided_by,
  });

  it('renders all three deciders on decided rows', async () => {
    state.history = [
      hist('h1', { kind: 'operator', overrides: [] }),
      hist('h2', { kind: 'auditor', overrides: [] }),
      hist('h3', { kind: 'override', overrides: [{ override_id: 'ovr_a', scope_text: 'every use' }] }),
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByLabelText('Show decision history'));

    const labels = screen.getAllByTestId('decided-by').map((e) => e.textContent);
    expect(labels).toEqual([
      'decided by you',
      'decided by the auditor',
      'decided by override ovr_a (every use)',
    ]);
  });

  it('lists every override of a multi-override decision, never as the operator', async () => {
    state.history = [hist('h1', {
      kind: 'override',
      overrides: [
        { override_id: 'ovr_a', scope_text: 'every use' },
        { override_id: 'ovr_b', scope_text: 'only where target is in Jira project TASKS' },
      ],
    })];
    render(<DecisionsView />);
    await userEvent.click(screen.getByLabelText('Show decision history'));

    const label = screen.getByTestId('decided-by');
    expect(label).toHaveAttribute('data-kind', 'override');
    expect(label).toHaveTextContent('override ovr_a (every use)');
    expect(label).toHaveTextContent('override ovr_b (only where target is in Jira project TASKS)');
    expect(label).not.toHaveTextContent('decided by you');
  });

  it('shows a shadow badge per shadowing override on a pending proposal', () => {
    state.proposals = [{
      id: 'p1', agent_id: 'jira-expert', intent: 'Tag it', created_at: hoursAgo(1),
      decided_by: null,
      shadow: [
        { override_id: 'ovr_a', k: 2, n: 5, complete: false },
        { override_id: 'ovr_b', k: 1, n: 3, complete: false },
      ],
    }];
    render(<DecisionsView />);

    expect(screen.getAllByTestId('shadow-badge').map((e) => e.textContent)).toEqual([
      'shadow 2 of 5 of override ovr_a',
      'shadow 1 of 3 of override ovr_b',
    ]);
    expect(screen.queryByTestId('decided-by')).not.toBeInTheDocument();
  });

  it('shows no badge on a pending proposal outside a shadow period', () => {
    state.proposals = [{
      id: 'p1', agent_id: 'jira-expert', intent: 'Tag it', created_at: hoursAgo(1),
      decided_by: null, shadow: [],
    }];
    render(<DecisionsView />);
    expect(screen.queryByTestId('shadow-badge')).not.toBeInTheDocument();
  });

  it('says who decided in the detail pane of a decided proposal', async () => {
    state.history = [hist('h1', { kind: 'auditor', overrides: [] })];
    state.detail = {
      id: 'h1', agent_id: 'ea', intent: 'intent h1', status: 'EXECUTED', created_at: hoursAgo(3),
      decided_at: hoursAgo(2), actions: [], evidence: [],
      decided_by: { kind: 'auditor', overrides: [] },
    };
    render(<DecisionsView />);
    await userEvent.click(screen.getByLabelText('Show decision history'));
    await userEvent.click(screen.getByText('intent h1'));
    await waitFor(() => expect(screen.getAllByTestId('decided-by')).toHaveLength(2));
  });
});

describe('DecisionsView waiting section', () => {
  const waitingRow = (over: Record<string, unknown>, waiting: Record<string, unknown>) => ({
    id: 'w1', agent_id: 'jira-expert', intent: 'Create JIRA-9', status: 'RETRY_PENDING',
    session_id: 's1', created_at: hoursAgo(2),
    waiting: {
      dependencies: ['jira'], down_since: null, attempts: 2, next_retry: null,
      interrupted: false, completed_actions: 0, failing_despite_probe: false,
      last_error: null, ...waiting,
    },
    ...over,
  });

  it('says what an approved proposal waits on, since when, and when it retries', () => {
    state.waiting = [waitingRow({}, {
      dependencies: ['graph', 'embedder'],
      down_since: '2026-10-27T14:03:00Z', next_retry: '2026-10-27T15:03:00Z',
    })];
    render(<DecisionsView />);

    const line = screen.getByTestId('waiting-state');
    expect(line).toHaveTextContent('approved — waiting on graph, embedder (down since');
    expect(line).toHaveTextContent('retry 3 at');
  });

  it('says an interrupted execution waits for the operator', () => {
    state.waiting = [waitingRow({}, { interrupted: true })];
    render(<DecisionsView />);
    expect(screen.getByTestId('waiting-state'))
      .toHaveTextContent('interrupted by a restart; retry or dismiss');
  });

  it('names the dependency and the error when it fails despite a healthy probe', () => {
    state.waiting = [waitingRow({}, {
      dependencies: ['jira'], failing_despite_probe: true, last_error: 'HTTP 403 forbidden',
    })];
    render(<DecisionsView />);
    expect(screen.getByTestId('waiting-state'))
      .toHaveTextContent('failing despite a healthy jira: HTTP 403 forbidden');
  });

  it('does not count waiting proposals as pending', () => {
    state.waiting = [waitingRow({}, {}), waitingRow({ id: 'w2' }, {})];
    render(<DecisionsView />);
    expect(screen.getByText('0 pending')).toBeInTheDocument();
    expect(screen.getAllByTestId('waiting-row')).toHaveLength(2);
  });

  it('enables Dismiss on a waiting proposal and offers neither Approve nor Reject', async () => {
    const w = waitingRow({}, { interrupted: true, completed_actions: 1 });
    state.waiting = [w];
    state.detail = {
      ...w, actions: [{ capability: 'jira.add_comment' }, { capability: 'graph.add_episode' }],
      evidence: [], expected_effect: '',
    };
    render(<DecisionsView />);

    await userEvent.click(screen.getByTestId('waiting-row'));
    const dismiss = await screen.findByRole('button', { name: 'Dismiss' });
    expect(dismiss).toBeEnabled();
    expect(screen.queryByRole('button', { name: /approve/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /reject/i })).not.toBeInTheDocument();
    expect(screen.getByTestId('waiting-detail')).toHaveTextContent('1 of 2 actions had landed');

    await userEvent.click(dismiss);
    await waitFor(() => expect(state.dismiss).toHaveBeenCalledWith('w1', ''));
  });

  it('offers Retry now on a plain waiting proposal, scoped to its dependency', async () => {
    const w = waitingRow({}, { dependencies: ['jira'] });
    state.waiting = [w];
    state.detail = { ...w, actions: [{ capability: 'jira.add_comment' }], evidence: [], expected_effect: '' };
    render(<DecisionsView />);

    await userEvent.click(screen.getByTestId('waiting-row'));
    const retry = await screen.findByRole('button', { name: 'Retry waiting work on jira' });
    expect(retry).toBeEnabled();
    await userEvent.click(retry);

    await waitFor(() => expect(state.retryWaiting).toHaveBeenCalledWith('jira', false));
    expect(await screen.findByTestId('waiting-retry-result')).toHaveTextContent('drove 1');
    // No confirm for a plain retry.
    expect(screen.queryByText('Retry an interrupted write?')).not.toBeInTheDocument();
  });

  it('asks before retrying an INTERRUPTED proposal and only then sends includeInterrupted', async () => {
    const w = waitingRow({}, { dependencies: ['graph'], interrupted: true, completed_actions: 1 });
    state.waiting = [w];
    state.detail = { ...w, actions: [{ capability: 'a' }, { capability: 'b' }], evidence: [], expected_effect: '' };
    render(<DecisionsView />);

    await userEvent.click(screen.getByTestId('waiting-row'));
    await userEvent.click(await screen.findByRole('button', { name: 'Retry interrupted work on graph' }));

    // The explicit step: nothing has been sent yet.
    expect(await screen.findByText('Retry an interrupted write?')).toBeInTheDocument();
    expect(screen.getByText(/may already have landed/)).toBeInTheDocument();
    expect(state.retryWaiting).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: 'Keep waiting' }));
    expect(state.retryWaiting).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: 'Retry interrupted work on graph' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Retry anyway' }));
    await waitFor(() => expect(state.retryWaiting).toHaveBeenCalledWith('graph', true));
  });

  it('keeps Dismiss beside the new button', async () => {
    const w = waitingRow({}, {});
    state.waiting = [w];
    state.detail = { ...w, actions: [], evidence: [], expected_effect: '' };
    render(<DecisionsView />);
    await userEvent.click(screen.getByTestId('waiting-row'));
    expect(await screen.findByRole('button', { name: 'Dismiss' })).toBeEnabled();
  });
});

describe('DecisionsView redraft chain', () => {
  // Shapes mirror tests/test_world_moved_wire.py, which pins them from the backend.
  const link = (id: string, over: Record<string, unknown> = {}) => ({
    id, status: 'FAILED', verdict: 'approved', approver: 'operator',
    decided_at: hoursAgo(5), chain_exhausted: false,
    failure: {
      capability: 'confluence.update_page', error: 'stale version',
      world_moved: { target: 'confluence:page:42', expected: 'v1', actual: 'v2',
                     what_moved: `page 42 moved after ${id}` },
    },
    ...over,
  });
  const redraftRow = (over: Record<string, unknown> = {}) => ({
    id: 'r3', agent_id: 'confluence-expert', intent: 'Update page 42', status: 'AWAITING_HUMAN',
    session_id: 's1', created_at: hoursAgo(1),
    redraft: { of: 'r2', root: 'r0', cause: 'world_moved', world_moved_count: 3 },
    chain: [link('r0'), link('r1'), link('r2')],
    chain_exhausted: false, redraft_limit: 3,
    ...over,
  });

  it('words a world-moved redraft with its parent, what moved and n of the limit', () => {
    state.proposals = [redraftRow()];
    render(<DecisionsView />);

    const chip = screen.getByTestId('redraft-chip');
    expect(chip).toHaveAttribute('data-cause', 'world_moved');
    expect(chip).toHaveTextContent('redraft of r2 · the world moved: page 42 moved after r2 · 3 of 3');
  });

  it('lists the chain in the detail pane, oldest first, with verdict, approver and what moved', async () => {
    const row = redraftRow();
    state.proposals = [row];
    state.detail = { ...row, actions: [], evidence: [], expected_effect: '' };
    render(<DecisionsView />);

    await userEvent.click(screen.getByText('Update page 42'));
    const links = await screen.findAllByTestId('chain-link');

    expect(links).toHaveLength(3);
    expect(links[0]).toHaveTextContent('first draft');
    expect(links[0]).toHaveTextContent('r0');
    expect(links[2]).toHaveTextContent('redraft 2');
    expect(links[2]).toHaveTextContent('r2');
    expect(links[1]).toHaveTextContent('approved by operator');
    expect(links[1]).toHaveTextContent('the world moved: page 42 moved after r1');
  });

  it('names a rejected redraft by its cause', () => {
    state.proposals = [redraftRow({
      redraft: { of: 'r0', root: 'r0', cause: 'rejected', world_moved_count: 0 },
      chain: [link('r0', { status: 'REJECTED', verdict: 'rejected', failure: null })],
    })];
    render(<DecisionsView />);

    expect(screen.getByTestId('redraft-chip')).toHaveTextContent('redraft after your rejection');
    expect(screen.getByTestId('redraft-chip')).toHaveAttribute('data-cause', 'rejected');
  });

  it('names a redraft after a failed execution by its cause', () => {
    state.proposals = [redraftRow({
      redraft: { of: 'r0', root: 'r0', cause: 'failed', world_moved_count: 0 },
      chain: [link('r0', { failure: { capability: 'x', error: 'boom', world_moved: null } })],
    })];
    render(<DecisionsView />);

    expect(screen.getByTestId('redraft-chip')).toHaveTextContent('redraft after a failed execution');
  });

  it('renders nothing for a first draft', () => {
    state.proposals = [redraftRow({ redraft: null, chain: [] })];
    render(<DecisionsView />);

    expect(screen.queryByTestId('redraft-chip')).not.toBeInTheDocument();
    expect(screen.queryByTestId('redraft-limit-reached')).not.toBeInTheDocument();
  });

  it('marks an exhausted chain in the history list, and only a FAILED end of one', async () => {
    state.history = [
      redraftRow({ id: 'r3', status: 'FAILED', decided_at: hoursAgo(1), chain_exhausted: true }),
      redraftRow({ id: 'r2', status: 'FAILED', decided_at: hoursAgo(2), chain_exhausted: false,
                   intent: 'Update page 42 earlier' }),
    ];
    render(<DecisionsView />);
    await userEvent.click(screen.getByLabelText('Show decision history'));

    const marks = screen.getAllByTestId('redraft-limit-reached');
    expect(marks).toHaveLength(1);
    expect(marks[0]).toHaveTextContent('redraft limit reached');
  });
});

/**
 * "Graph already holds": advisory, lazy, and only for a pending proposal with
 * an episode. The payload shape is pinned by tests/test_proposal_graph_known.py;
 * these hold the four rendered states and the no-request rule.
 */
describe('DecisionsView graph already holds', () => {
  const episodeAction = {
    capability: 'graph.add_episode',
    arguments: { name: 'Jane Doe account', episode_body: 'Jane Doe opened an account.', scope: 'shared' },
  };
  const open = async (status = 'AWAITING_HUMAN', actions: unknown[] = [{ capability: 'jira.add_comment' }, episodeAction]) => {
    state.proposals = [
      { id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', created_at: hoursAgo(1) },
    ];
    state.detail = {
      id: 'p1', agent_id: 'knowledge-steward', intent: 'Record it', status,
      created_at: hoursAgo(1), evidence: [], actions,
    };
    render(<DecisionsView />);
    await userEvent.click(screen.getByText('Record it'));
  };

  it('shows facts with their validity and entities with their summaries, under the episode only', async () => {
    state.graphKnown = {
      proposal_id: 'p1',
      episodes: [{
        action_index: 1, name: 'Jane Doe account',
        facts: [
          { uuid: 'f1', fact: 'Jane Doe banks with Example Credit Union', valid_at: '2026-01-02T12:00:00Z', invalid_at: null },
          { uuid: 'f2', fact: 'Jane Doe lived on Elm Street', valid_at: null, invalid_at: '2026-03-05T12:00:00Z' },
        ],
        entities: [{ uuid: 'n1', name: 'Jane Doe', summary: 'A member of Example Credit Union.' }],
      }],
    };
    await open();
    const block = await screen.findByTestId('graph-known');
    await waitFor(() => expect(block).toHaveTextContent('Jane Doe banks with Example Credit Union'));
    expect(block).toHaveTextContent(/valid from .*2026/);
    expect(block).toHaveTextContent(/ended .*2026/);
    expect(block).toHaveTextContent('A member of Example Credit Union.');
    expect(screen.getAllByTestId('graph-known')).toHaveLength(1);
    expect(state.getGraphKnown).toHaveBeenCalledTimes(1);
  });

  it('says so when the graph holds nothing', async () => {
    await open();
    await waitFor(() => expect(screen.getByTestId('graph-known')).toHaveTextContent(
      "nothing found in the graph for this episode's subject"));
  });

  it('shows a failed read as a warning with its reason, never as the empty state', async () => {
    state.graphKnownError = 'graph unavailable: bolt unreachable';
    await open();
    const block = await screen.findByTestId('graph-known');
    await waitFor(() => expect(block).toHaveTextContent('graph unavailable — bolt unreachable'));
    // The API's message already opens "graph unavailable: "; the block says it once.
    expect(block.textContent?.match(/graph unavailable/g)).toHaveLength(1);
    expect(block).toHaveTextContent('bolt unreachable');
    expect(block).not.toHaveTextContent('nothing found');
    expect(block.querySelector('.text-yellow-600')).not.toBeNull();
  });

  it('makes no request for a decided proposal', async () => {
    await open('EXECUTED');
    await waitFor(() => expect(screen.getByText('graph.add_episode')).toBeInTheDocument());
    expect(screen.queryByTestId('graph-known')).not.toBeInTheDocument();
    expect(state.getGraphKnown).not.toHaveBeenCalled();
  });

  it('makes no request for a pending proposal with no episode', async () => {
    await open('AWAITING_HUMAN', [{ capability: 'jira.add_comment' }]);
    await waitFor(() => expect(screen.getByText('jira.add_comment')).toBeInTheDocument());
    expect(state.getGraphKnown).not.toHaveBeenCalled();
  });
});
