import { describe, expect, it, vi, beforeEach } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithQueryClient } from '@/test/test-utils';
import BudSyncTrialPage from './bud-sync-trial';

const noActiveBaselineStatus = {
  sourceMaxSyncedAt: null,
  sourceRowCount: 0,
  matchedLearnerCount: 0,
  unmatchedLearnerCount: 0,
  activeBaseline: null,
};

const activeBaselineStatus = {
  sourceMaxSyncedAt: '2026-06-01T00:00:00Z',
  sourceRowCount: 12,
  matchedLearnerCount: 5,
  unmatchedLearnerCount: 7,
  activeBaseline: { id: 3, establishedAt: '2026-06-01T09:00:00Z', establishedBy: 1, status: 'active' },
};

const settings = {
  organisationName: 'Skills4Group',
  lowAttendanceThreshold: 85,
  budSyncMaxLearnerCreations: 10,
  budSyncMaxLearnerUpdates: 25,
  budSyncMaxCohortCreations: 5,
  budSyncMaxTutorTransfers: 5,
};

const defaultSummary = {
  statusChangesCount: 1,
  newLearnersCount: 1,
  conflictsCount: 1,
  statusChangesAppliedToday: 0,
  learnersCreatedToday: 0,
  lastSuccessfulSyncAt: null,
};

const conflictItem = {
  id: 1, syncJobId: 9, sourceIdentifier: 'PLAN-1', matchStatus: 'conflict', actionType: 'none',
  internalLearnerId: null, proposedValues: {}, previousValues: {}, warnings: ['No active internal Tutor is linked to this Bud tutor_id.'], reason: 'tutor_unmatched',
  approved: false, applied: false, outcome: null, errorCode: null, processedAt: null,
  sourceLearnerReference: 'BUD-REF-1', sourceFirstName: 'Ada', sourceLastName: 'Lovelace', createdAt: '2026-07-01T09:00:00Z',
};

// A "learner re-enrolled on a new Bud standard" sibling pair -- the old,
// now-stale linked enrolment (no action available) and the new, unlinked
// one (offers a Resolve action). See classify_row/relink_to_new_enrollment.
const oldEnrollmentConflict = {
  id: 20, syncJobId: 9, sourceIdentifier: 'PLAN-OLD', matchStatus: 'conflict', actionType: 'none',
  internalLearnerId: 55, proposedValues: { programmeName: 'Pharmacy Services Assistant v3.1', statusDesc: 'Withdrawn' },
  previousValues: {}, warnings: [], reason: 'linked_bud_record_has_sibling_enrollment', approved: false,
  applied: false, outcome: null, errorCode: null, processedAt: null, createdAt: '2026-07-01T09:00:00Z',
  sourceLearnerReference: 'BUD000516454', sourceFirstName: 'Alicia', sourceLastName: 'Dawes',
};

const newEnrollmentConflict = {
  id: 21, syncJobId: 9, sourceIdentifier: 'PLAN-NEW', matchStatus: 'conflict', actionType: 'none',
  internalLearnerId: null, proposedValues: { programmeName: 'Pharmacy Technician (Integrated)', statusDesc: 'In Progress' },
  previousValues: {}, warnings: [], reason: 'learner_reference_matches_multiple_bud_rows', approved: false,
  applied: false, outcome: null, errorCode: null, processedAt: null, createdAt: '2026-07-01T09:00:00Z',
  sourceLearnerReference: 'BUD000516454', sourceFirstName: 'Alicia', sourceLastName: 'Dawes',
};

const newItem = {
  id: 2, syncJobId: 9, sourceIdentifier: 'PLAN-2', matchStatus: 'new', actionType: 'create_learner',
  internalLearnerId: null,
  proposedValues: {
    learner: { learnerRef: 'BUD-1', level: '3', firstName: 'Grace', lastName: 'Hopper', startDate: '2026-08-01', programme: 'Pharmacy Technician' },
    tutor: { budTutorId: 'T1', internalTutorId: 5 },
    budStatus: 'In Progress',
  },
  previousValues: {}, warnings: [], reason: 'new_bud_record_after_baseline',
  approved: false, applied: false, outcome: null, errorCode: null, processedAt: null,
  sourceLearnerReference: 'BUD-REF-2', sourceFirstName: 'Grace', sourceLastName: 'Hopper', createdAt: '2026-07-01T09:00:00Z',
};

const statusChangeItem = {
  id: 3, syncJobId: 9, sourceIdentifier: 'PLAN-3', matchStatus: 'status_change', actionType: 'change_status',
  internalLearnerId: 42,
  proposedValues: {
    statusChange: {
      previousAcceptedStatusDesc: 'In Progress', currentStatusDesc: 'On Break', currentLearnerStatus: 'active',
      kind: 'automatic', targetStatus: 'paused', dateField: null, effectiveDate: null,
    },
  },
  previousValues: {}, warnings: [], reason: 'post_baseline_bud_change',
  approved: true, applied: false, outcome: null, errorCode: null, processedAt: null,
  sourceLearnerReference: 'BUD-REF-3', sourceFirstName: 'Rosa', sourceLastName: 'Parks', createdAt: '2026-07-02T10:00:00Z',
};

const needsDateStatusChangeItem = {
  ...statusChangeItem,
  id: 4, sourceIdentifier: 'PLAN-4', approved: false,
  proposedValues: {
    statusChange: {
      previousAcceptedStatusDesc: 'In Progress', currentStatusDesc: 'Withdrawn', currentLearnerStatus: 'active',
      kind: 'needs_date', targetStatus: 'withdrawn', dateField: 'withdrawalDate', effectiveDate: null,
    },
  },
  sourceLearnerReference: 'BUD-REF-4', sourceFirstName: 'Marie', sourceLastName: 'Curie',
};

let currentStatus: typeof noActiveBaselineStatus | typeof activeBaselineStatus = noActiveBaselineStatus;
let currentJob: any = null;
let currentSummary: any = defaultSummary;
let statusChangeItems: any[] = [statusChangeItem];
let newLearnerItems: any[] = [newItem];
let conflictItems: any[] = [conflictItem];
// Overrides new learners' reported total independently of newLearnerItems'
// own length, so tests can simulate "more pages exist beyond this one"
// without needing the mock to actually slice a large array per page.
let newLearnersTotalOverride: number | null = null;
// Only set by the cross-page-selection test -- lets the mock return
// different items per page instead of the same fixed newLearnerItems list.
let newLearnerItemsByPage: Record<number, any[]> | null = null;
const mutateSpies = {
  establish: vi.fn(),
  reset: vi.fn(),
  preview: vi.fn(),
  updateItem: vi.fn(),
  bulkApprove: vi.fn(),
  commit: vi.fn(),
  linkExisting: vi.fn(),
  relink: vi.fn(),
};

vi.mock('@workspace/api-client-react', () => ({
  useGetBudSyncStatus: () => ({ data: currentStatus, isLoading: false }),
  useGetSettings: () => ({ data: settings }),
  useEstablishBudSyncBaseline: () => ({ mutate: mutateSpies.establish, isPending: false }),
  useResetBudSyncBaseline: () => ({ mutate: mutateSpies.reset, isPending: false }),
  useCreateBudSyncPreview: () => ({ mutate: mutateSpies.preview, isPending: false }),
  useUpdateBudSyncJobItem: () => ({ mutate: mutateSpies.updateItem, isPending: false }),
  useBulkApproveBudSyncJobItems: () => ({ mutate: mutateSpies.bulkApprove, isPending: false }),
  useCommitBudSyncJob: () => ({ mutate: mutateSpies.commit, isPending: false }),
  useLinkBudSyncJobItemToExistingLearner: () => ({ mutate: mutateSpies.linkExisting, isPending: false }),
  useRelinkBudSyncJobItem: () => ({ mutate: mutateSpies.relink, isPending: false }),
  useGetBudSyncJob: () => ({ data: currentJob }),
  useGetBudSyncJobSummary: () => ({ data: currentSummary }),
  useListLearners: () => ({ data: { items: [], total: 0, page: 1, pageSize: 10 } }),
  useListBudSyncJobItems: (_jobId: number, params: { matchStatus?: string; page?: number; pageSize?: number }) => {
    const newLearnerTotal = newLearnersTotalOverride ?? (newLearnerItemsByPage ? Object.values(newLearnerItemsByPage).flat().length : newLearnerItems.length);
    // A request whose pageSize already covers the whole total (as a
    // commit-scope fetch does) returns every page's items concatenated,
    // same as a real backend paginating over the full set in one go --
    // not just whichever single page key happens to be requested.
    const newLearnerItemsForRequest = newLearnerItemsByPage
      ? ((params?.pageSize ?? 25) >= newLearnerTotal
          ? Object.keys(newLearnerItemsByPage).map(Number).sort((a, b) => a - b).flatMap((k) => newLearnerItemsByPage![k])
          : (newLearnerItemsByPage[params?.page ?? 1] ?? []))
      : newLearnerItems;
    const items = params?.matchStatus === 'status_change' ? statusChangeItems
      : params?.matchStatus === 'new' ? newLearnerItemsForRequest
      : params?.matchStatus === 'conflict' ? conflictItems
      : [];
    const total = params?.matchStatus === 'new' ? newLearnerTotal : items.length;
    return { data: { items, total, page: params?.page ?? 1, pageSize: params?.pageSize ?? 200 }, isLoading: false };
  },
  getGetBudSyncStatusQueryKey: () => ['bud-sync-status'],
  getGetBudSyncJobQueryKey: (id: number) => ['bud-sync-job', id],
  getGetBudSyncJobSummaryQueryKey: (id: number) => ['bud-sync-job-summary', id],
  getListBudSyncJobItemsQueryKey: (id: number) => ['bud-sync-job-items', id],
  getListLearnersQueryKey: () => ['learners'],
}));

describe('BudSyncTrialPage', () => {
  beforeEach(() => {
    currentStatus = noActiveBaselineStatus;
    currentJob = null;
    currentSummary = defaultSummary;
    statusChangeItems = [statusChangeItem];
    newLearnerItems = [newItem];
    conflictItems = [conflictItem];
    newLearnersTotalOverride = null;
    newLearnerItemsByPage = null;
    Object.values(mutateSpies).forEach((spy) => spy.mockReset());
  });

  it('shows the trial banner', () => {
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByText(/regardless of when their Bud record first appeared/i)).toBeInTheDocument();
  });

  it('offers Establish Trial Baseline when no baseline is active, and disables Check Bud for Changes', () => {
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByRole('button', { name: /Establish Trial Baseline/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Check Bud for Changes/i })).toBeDisabled();
  });

  it('shows baseline status and a Reset button, and enables Check Bud for Changes, once a baseline is active', () => {
    currentStatus = activeBaselineStatus;
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByText(/Baseline #3/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Reset Baseline/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Check Bud for Changes/i })).not.toBeDisabled();
  });

  const activateJob = () => {
    currentStatus = activeBaselineStatus;
    currentJob = {
      id: 9, baselineId: 3, status: 'ready', totalSourceRowsExamined: 12, newLearnersDetected: 1,
      learnerUpdatesDetected: 0, conflictCount: 1, skippedCount: 3, statusChangesDetected: 1,
      appliedCount: 0, errorCount: 0, correlationId: 'corr-abc',
    };
  };

  it('shows actionable summary cards reflecting the backend-computed counts', () => {
    activateJob();
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByText('Status changes requiring processing')).toBeInTheDocument();
    expect(screen.getByText('New learners requiring review')).toBeInTheDocument();
    expect(screen.getByText('Conflicts requiring investigation')).toBeInTheDocument();
    expect(screen.getByText('Last successful sync')).toBeInTheDocument();
  });

  it('Status Changes tab displays only status changes, with the transition arrow and no Identifier column', () => {
    activateJob();
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByText('BUD-REF-3')).toBeInTheDocument();
    expect(screen.getByText('Rosa')).toBeInTheDocument();
    expect(screen.getByText('In Progress')).toBeInTheDocument();
    expect(screen.getByText('On Break')).toBeInTheDocument();
    expect(screen.queryByText('PLAN-3')).not.toBeInTheDocument();
    expect(screen.queryByText('Identifier')).not.toBeInTheDocument();
    // New Learners / Conflicts tab content is not simultaneously visible.
    expect(screen.queryByText('Grace')).not.toBeInTheDocument();
  });

  it('an automatic status change shows an Applied-pending outcome and no checkbox', () => {
    activateJob();
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.queryByRole('checkbox', { name: /approve item 3/i })).not.toBeInTheDocument();
    expect(screen.getByText(/approved.*pending commit/i)).toBeInTheDocument();
  });

  it('a needs_date status change shows an Awaiting information outcome', () => {
    activateJob();
    statusChangeItems = [needsDateStatusChangeItem];
    renderWithQueryClient(<BudSyncTrialPage />);
    expect(screen.getByText(/awaiting information/i)).toBeInTheDocument();
  });

  it('New Learners tab shows only unmatched eligible learners with a selection checkbox', async () => {
    activateJob();
    const user = userEvent.setup();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));
    expect(screen.getByText('BUD-REF-2')).toBeInTheDocument();
    expect(screen.getByText('Grace')).toBeInTheDocument();
    expect(screen.getByText('In Progress')).toBeInTheDocument();
    const checkboxes = screen.getAllByRole('checkbox');
    checkboxes.forEach((cb) => expect(cb).not.toBeChecked());
  });

  it('New Learners tab paginates once there are more results than fit on one page', async () => {
    activateJob();
    newLearnersTotalOverride = 30; // more than one page at pageSize 25
    const user = userEvent.setup();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    expect(screen.getByTestId('new-learners-pager-summary').textContent).toMatch(/showing 1 to 25 of 30 new learners/i);
    expect(screen.getByRole('button', { name: /previous page of new learners/i })).toBeDisabled();
    const next = screen.getByRole('button', { name: /next page of new learners/i });
    expect(next).not.toBeDisabled();

    await user.click(next);
    expect(screen.getByTestId('new-learners-pager-summary').textContent).toMatch(/showing 26 to 30 of 30 new learners/i);
  });

  it('keeps a selection made on an earlier page when bulk-approving after navigating to a later one', async () => {
    const user = userEvent.setup();
    activateJob();
    const noIncomingRefOrLevel = { ...newItem.proposedValues.learner, learnerRef: null, level: null };
    const page1Item = {
      ...newItem, id: 10, sourceLearnerReference: 'BUD-P1',
      proposedValues: { ...newItem.proposedValues, learner: noIncomingRefOrLevel },
    };
    const page2Item = {
      ...newItem, id: 11, sourceLearnerReference: 'BUD-P2',
      proposedValues: { ...newItem.proposedValues, learner: noIncomingRefOrLevel },
    };
    newLearnersTotalOverride = 30;
    newLearnerItemsByPage = { 1: [page1Item], 2: [page2Item] };
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    await user.click(screen.getByRole('checkbox', { name: /select item 10/i }));
    await user.click(screen.getByRole('button', { name: /next page of new learners/i }));
    await user.click(screen.getByRole('checkbox', { name: /select item 11/i }));
    await user.click(screen.getByRole('button', { name: /approve.*create selected/i }));

    expect(mutateSpies.bulkApprove).toHaveBeenCalledWith(
      {
        jobId: 9,
        data: {
          items: [
            { itemId: 10, learnerRef: 'BUD-P1', level: '3' },
            { itemId: 11, learnerRef: 'BUD-P2', level: '3' },
          ],
        },
      },
      expect.anything(),
    );
  });

  it('commits items approved on an earlier page, not just the page on screen when Commit is pressed', async () => {
    const user = userEvent.setup();
    activateJob();
    const page1Item = { ...newItem, id: 10, sourceLearnerReference: 'BUD-P1', approved: true };
    const page2Item = { ...newItem, id: 11, sourceLearnerReference: 'BUD-P2', approved: true };
    newLearnersTotalOverride = 30;
    newLearnerItemsByPage = { 1: [page1Item], 2: [page2Item] };
    renderWithQueryClient(<BudSyncTrialPage />);

    // Commit reads activeJobId, which the component only sets from
    // previewMutation's onSuccess -- simulate the "Check Bud for Changes"
    // flow actually completing, same as it would in the real app.
    await user.click(screen.getByRole('button', { name: /Check Bud for Changes/i }));
    const previewCall = mutateSpies.preview.mock.calls[mutateSpies.preview.mock.calls.length - 1];
    previewCall[1].onSuccess(currentJob);

    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    // Never navigate to page 2 -- the admin approved both pages earlier in
    // the session and is committing from page 1, same as the reported bug.
    // Default statusChangeItem is also pre-approved, so the full set is
    // that item plus both New Learner pages.
    const commitButton = await screen.findByRole('button', { name: /Commit \d+ Approved Changes?/i });
    expect(commitButton).not.toBeDisabled();
    await user.click(commitButton);
    await user.type(screen.getByLabelText(/approval reason/i), 'Reviewed and approved');
    await user.click(screen.getByRole('button', { name: /Confirm Commit/i }));

    expect(mutateSpies.commit).toHaveBeenCalledWith(
      expect.objectContaining({
        jobId: 9,
        data: expect.objectContaining({ itemIds: [statusChangeItem.id, 10, 11], approvalReason: 'Reviewed and approved' }),
      }),
      expect.anything(),
    );
  });

  it('Conflicts tab displays unsafe records with no selection checkboxes', async () => {
    activateJob();
    const user = userEvent.setup();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /conflicts/i }));
    expect(screen.getByText('BUD-REF-1')).toBeInTheDocument();
    expect(screen.getByText(/tutor unmatched/i)).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('Sync History tab shows technical job information', async () => {
    activateJob();
    const user = userEvent.setup();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /sync history/i }));
    expect(screen.getByText('Bud rows examined')).toBeInTheDocument();
    expect(screen.getByText('corr-abc')).toBeInTheDocument();
  });

  it('New Learners tab lets an admin override the defaulted Ref/Level inline and bulk-approve selected rows', async () => {
    const user = userEvent.setup();
    activateJob();
    newLearnerItems = [{ ...newItem, proposedValues: { ...newItem.proposedValues, learner: { ...newItem.proposedValues.learner, learnerRef: null, level: null } } }];
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    const refInput = screen.getByLabelText(/learner reference for item 2/i);
    const levelInput = screen.getByLabelText(/level for item 2/i);
    await user.clear(refInput);
    await user.type(refInput, 'BUD-NEW-1');
    await user.clear(levelInput);
    await user.type(levelInput, '4');
    await user.click(screen.getByRole('checkbox', { name: /select item 2/i }));

    const approveButton = screen.getByRole('button', { name: /approve.*create selected/i });
    expect(approveButton).not.toBeDisabled();
    await user.click(approveButton);

    expect(mutateSpies.bulkApprove).toHaveBeenCalledWith(
      { jobId: 9, data: { items: [{ itemId: 2, learnerRef: 'BUD-NEW-1', level: '4' }] } },
      expect.anything(),
    );
  });

  it('New Learners tab defaults Ref to the source identifier and Level to 3', async () => {
    const user = userEvent.setup();
    activateJob();
    newLearnerItems = [{ ...newItem, proposedValues: { ...newItem.proposedValues, learner: { ...newItem.proposedValues.learner, learnerRef: null, level: null } } }];
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    expect(screen.getByLabelText(/learner reference for item 2/i)).toHaveValue('BUD-REF-2');
    expect(screen.getByLabelText(/level for item 2/i)).toHaveValue('3');
  });

  it('New Learners tab defaults Level to 2 for a "Services" programme', async () => {
    const user = userEvent.setup();
    activateJob();
    newLearnerItems = [{
      ...newItem,
      proposedValues: {
        ...newItem.proposedValues,
        learner: { ...newItem.proposedValues.learner, level: null, programme: 'Business Administration Services' },
      },
    }];
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    expect(screen.getByLabelText(/level for item 2/i)).toHaveValue('2');
  });

  it('bulk-approves with the defaulted Ref/Level for a row the admin never edited', async () => {
    const user = userEvent.setup();
    activateJob();
    newLearnerItems = [{ ...newItem, proposedValues: { ...newItem.proposedValues, learner: { ...newItem.proposedValues.learner, learnerRef: null, level: null } } }];
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));

    await user.click(screen.getByRole('checkbox', { name: /select item 2/i }));
    await user.click(screen.getByRole('button', { name: /approve.*create selected/i }));

    expect(mutateSpies.bulkApprove).toHaveBeenCalledWith(
      { jobId: 9, data: { items: [{ itemId: 2, learnerRef: 'BUD-REF-2', level: '3' }] } },
      expect.anything(),
    );
  });

  it('Approve & Create Selected is disabled until at least one row is selected', async () => {
    const user = userEvent.setup();
    activateJob();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));
    expect(screen.getByRole('button', { name: /approve.*create selected/i })).toBeDisabled();
  });

  it('the commit confirmation dialog always shows zero historical attendance changes', async () => {
    const user = userEvent.setup();
    activateJob();
    newLearnerItems = [{ ...newItem, approved: true }];
    renderWithQueryClient(<BudSyncTrialPage />);

    await user.click(screen.getByRole('button', { name: /Commit \d+ Approved Change/i }));
    expect(await screen.findByText('Historical attendance changes: 0')).toBeInTheDocument();
  });

  it('establishing a baseline calls the mutation', async () => {
    const user = userEvent.setup();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('button', { name: /Establish Trial Baseline/i }));
    expect(mutateSpies.establish).toHaveBeenCalled();
  });

  it('offers a Mark as already represented action that opens a learner search dialog', async () => {
    const user = userEvent.setup();
    activateJob();
    renderWithQueryClient(<BudSyncTrialPage />);
    await user.click(screen.getByRole('tab', { name: /new learners/i }));
    await user.click(screen.getByRole('button', { name: /already represented/i }));
    expect(await screen.findByText(/mark grace hopper as already represented/i)).toBeInTheDocument();
  });

  describe('re-enrolment resolution (a learner re-enrolled on a new Bud standard)', () => {
    it('offers a Resolve action only for the "multiple Bud rows" conflict reason', async () => {
      activateJob();
      conflictItems = [oldEnrollmentConflict, newEnrollmentConflict, conflictItem];
      const user = userEvent.setup();
      renderWithQueryClient(<BudSyncTrialPage />);
      await user.click(screen.getByRole('tab', { name: /conflicts/i }));

      const rows = screen.getAllByRole('row');
      const newEnrollmentRow = rows.find((r) => r.textContent?.includes('BUD000516454') && r.textContent?.includes('matches multiple'));
      const oldEnrollmentRow = rows.find((r) => r.textContent?.includes('BUD000516454') && r.textContent?.includes('sibling enrollment'));
      const unrelatedRow = rows.find((r) => r.textContent?.includes('BUD-REF-1'));

      expect(newEnrollmentRow && within(newEnrollmentRow).queryByRole('button', { name: /resolve/i })).toBeTruthy();
      expect(oldEnrollmentRow && within(oldEnrollmentRow).queryByRole('button', { name: /resolve/i })).toBeFalsy();
      expect(unrelatedRow && within(unrelatedRow).queryByRole('button', { name: /resolve/i })).toBeFalsy();
    });

    it('shows the old and new enrolment side by side before confirming', async () => {
      activateJob();
      conflictItems = [oldEnrollmentConflict, newEnrollmentConflict];
      const user = userEvent.setup();
      renderWithQueryClient(<BudSyncTrialPage />);
      await user.click(screen.getByRole('tab', { name: /conflicts/i }));

      await user.click(screen.getByRole('button', { name: /resolve/i }));

      expect(screen.getByText('Pharmacy Services Assistant v3.1')).toBeInTheDocument();
      expect(screen.getByText('Withdrawn')).toBeInTheDocument();
      expect(screen.getByText('Pharmacy Technician (Integrated)')).toBeInTheDocument();
      expect(screen.getByText('In Progress')).toBeInTheDocument();
    });

    it('confirming calls the relink mutation for the new enrolment item', async () => {
      activateJob();
      conflictItems = [oldEnrollmentConflict, newEnrollmentConflict];
      const user = userEvent.setup();
      renderWithQueryClient(<BudSyncTrialPage />);
      await user.click(screen.getByRole('tab', { name: /conflicts/i }));

      await user.click(screen.getByRole('button', { name: /resolve/i }));
      await user.click(screen.getByRole('button', { name: /switch to this enrolment/i }));

      expect(mutateSpies.relink).toHaveBeenCalledWith(
        { jobId: 9, itemId: 21, data: { confirmStatusMismatch: false } },
        expect.anything(),
      );
    });

    it('warns and blocks confirming when the new enrolment itself is already Withdrawn/Completed, until acknowledged', async () => {
      activateJob();
      const terminalNewEnrollment = {
        ...newEnrollmentConflict,
        proposedValues: { programmeName: 'Pharmacy Technician (Integrated)', statusDesc: 'Withdrawn' },
      };
      conflictItems = [oldEnrollmentConflict, terminalNewEnrollment];
      const user = userEvent.setup();
      renderWithQueryClient(<BudSyncTrialPage />);
      await user.click(screen.getByRole('tab', { name: /conflicts/i }));

      await user.click(screen.getByRole('button', { name: /resolve/i }));

      expect(screen.getByText(/already shows "Withdrawn" in Bud/i)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /switch to this enrolment/i })).toBeDisabled();

      await user.click(screen.getByRole('checkbox', { name: /genuinely the correct enrolment/i }));
      expect(screen.getByRole('button', { name: /switch to this enrolment/i })).toBeEnabled();

      await user.click(screen.getByRole('button', { name: /switch to this enrolment/i }));
      expect(mutateSpies.relink).toHaveBeenCalledWith(
        { jobId: 9, itemId: 21, data: { confirmStatusMismatch: true } },
        expect.anything(),
      );
    });
  });
});
