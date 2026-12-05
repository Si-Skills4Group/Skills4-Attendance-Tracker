import { describe, expect, it, vi, beforeEach } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Router, Route } from 'wouter';
import { memoryLocation } from 'wouter/memory-location';
import { renderWithQueryClient } from '@/test/test-utils';
import BudLearnerLinkBackfillPage from './bud-learner-link-backfill';

let mockCurrentUser: any;
let mockStatus: any;
let mockRunMutate: any;
let mockDrift: any;

vi.mock('@workspace/api-client-react', () => ({
  useGetCurrentUser: () => mockCurrentUser,
  useGetBudLearnerLinkBackfillStatus: () => mockStatus,
  getGetBudLearnerLinkBackfillStatusQueryKey: () => ['budLearnerLinkBackfillStatus'],
  useRunBudLearnerLinkBackfill: (opts: any) => ({
    mutate: () => mockRunMutate(opts),
    isPending: false,
  }),
  useGetBudLearnerLinkStatusDrift: () => mockDrift,
  getGetBudLearnerLinkStatusDriftQueryKey: () => ['budLearnerLinkStatusDrift'],
}));

function renderPage() {
  const location = memoryLocation({ path: '/bud-learner-link-backfill', record: true });
  renderWithQueryClient(
    <Router hook={location.hook} searchHook={location.searchHook}>
      <Route path="/bud-learner-link-backfill" component={BudLearnerLinkBackfillPage} />
    </Router>,
  );
}

beforeEach(() => {
  mockRunMutate = vi.fn();
  mockDrift = { data: { items: [] }, isLoading: false };
  mockStatus = {
    data: {
      eligibleCount: 1,
      sample: [{
        internalLearnerId: 1311, learnerRef: 'BUD000446442', firstName: 'Charlotte', lastName: 'Mais',
        budLearningPlanId: 'PLAN-CHARLOTTE', currentStatusDesc: 'On Break',
      }],
      status: {
        lastAttemptedAt: null, lastTriggeredBy: null, lastSucceededAt: null, lastCreatedCount: null, lastError: null,
      },
    },
    isLoading: false, isError: false,
  };
});

describe('BudLearnerLinkBackfillPage', () => {
  it('is not shown to a tutor', () => {
    mockCurrentUser = { data: { firstName: 'Sam', role: 'tutor', tutorId: 10 } };
    renderPage();
    expect(screen.getByText(/administrator access required/i)).toBeInTheDocument();
  });

  it('shows a learner awaiting a link with their current Bud status', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    renderPage();
    expect(screen.getByText('Charlotte Mais')).toBeInTheDocument();
    expect(screen.getByText('BUD000446442')).toBeInTheDocument();
    expect(screen.getByText('PLAN-CHARLOTTE')).toBeInTheDocument();
    expect(screen.getByText('On Break')).toBeInTheDocument();
    expect(screen.getByText(/1 matched learner\(s\) currently have no link/i)).toBeInTheDocument();
  });

  it('shows an empty state when no learners are eligible', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    mockStatus.data.eligibleCount = 0;
    mockStatus.data.sample = [];
    renderPage();
    expect(screen.getByText(/no learners are currently missing a link/i)).toBeInTheDocument();
  });

  it('disables the run button when there is nothing eligible', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    mockStatus.data.eligibleCount = 0;
    mockStatus.data.sample = [];
    renderPage();
    expect(screen.getByRole('button', { name: /run backfill/i })).toBeDisabled();
  });

  it('shows the last successful run and triggers the backfill', async () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    mockStatus.data.status = {
      lastAttemptedAt: '2026-12-05T09:00:00Z', lastTriggeredBy: 1,
      lastSucceededAt: '2026-12-05T09:00:00Z', lastCreatedCount: 2444, lastError: null,
    };
    renderPage();
    expect(screen.getByText(/last successful run/i)).toBeInTheDocument();
    expect(screen.getByText(/2444 learner\(s\) linked/i)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /run backfill/i }));
    expect(mockRunMutate).toHaveBeenCalled();
  });

  it('shows a failed run without hiding the last successful results', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    mockStatus.data.status = {
      lastAttemptedAt: '2026-12-05T10:00:00Z', lastTriggeredBy: 1,
      lastSucceededAt: '2026-12-04T09:00:00Z', lastCreatedCount: 2444, lastError: 'simulated backfill failure',
    };
    renderPage();
    expect(screen.getByText(/simulated backfill failure/i)).toBeInTheDocument();
    expect(screen.getByText(/last successful run:/i)).toBeInTheDocument();
    expect(screen.getByText('Charlotte Mais')).toBeInTheDocument();
  });

  it('does not show a status review section when there is no drift', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    renderPage();
    expect(screen.queryByText(/manual status review/i)).not.toBeInTheDocument();
  });

  it('shows learners needing manual status review, linked to their learner page', () => {
    mockCurrentUser = { data: { firstName: 'Alex', role: 'admin', tutorId: null } };
    mockDrift = {
      data: {
        items: [{
          internalLearnerId: 2201, learnerRef: 'BUD000999111', firstName: 'Jordan', lastName: 'Price',
          currentStatus: 'active', acceptedBudStatusDesc: 'Withdrawn', budLearningPlanId: 'PLAN-JORDAN',
          budImpliedStatus: 'withdrawn',
        }],
      },
      isLoading: false,
    };
    renderPage();
    expect(screen.getByText(/manual status review \(1\)/i)).toBeInTheDocument();
    const link = screen.getByText('Jordan Price').closest('a');
    expect(link).toHaveAttribute('href', '/learners/2201');
    expect(screen.getByText('active')).toBeInTheDocument();
    expect(screen.getByText('withdrawn')).toBeInTheDocument();
  });
});
