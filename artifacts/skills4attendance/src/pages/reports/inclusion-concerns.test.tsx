import { describe, expect, it, vi, beforeEach } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Router, Route } from 'wouter';
import { memoryLocation } from 'wouter/memory-location';
import { renderWithQueryClient } from '@/test/test-utils';
import InclusionConcernsReportPage from './inclusion-concerns';

let mockCurrentUser: any;
let mockConcernsList: any;
let mockActionsList: any;
let mockBarriersList: any;

vi.mock('@workspace/api-client-react', () => ({
  useGetCurrentUser: () => mockCurrentUser,
  useListInclusionConcerns: () => mockConcernsList,
  useListInclusionConcernActions: () => mockActionsList,
  useListInclusionApplicationBarriers: () => mockBarriersList,
}));

function renderPage() {
  const location = memoryLocation({ path: '/reports/inclusion-concerns', record: true });
  renderWithQueryClient(
    <Router hook={location.hook} searchHook={location.searchHook}>
      <Route path="/reports/inclusion-concerns" component={InclusionConcernsReportPage} />
    </Router>,
  );
}

const CONCERN = {
  id: 1, budConcernId: 'c-1', learnerReference: 'BUD001', title: 'A wellbeing concern',
  description: 'Some sensitive free text', severity: 'High', status: 'Open', closedReason: null,
  openActions: 1, overdueActions: 0, completedActions: 0, daysConcernOpen: 5,
  createdAtSource: '2026-10-01T00:00:00Z', lastModifiedAtSource: '2026-10-02T00:00:00Z',
  syncedAt: '2026-11-01T00:00:00Z', learnerName: 'Jamie Lee', learnerRef: 'BUD001',
  learnerStatus: 'active', cohortName: 'Cohort A',
};

beforeEach(() => {
  mockCurrentUser = { data: { role: 'tutor', canViewInclusionData: true }, isLoading: false };
  mockConcernsList = { data: { items: [CONCERN], total: 1, page: 1, pageSize: 25 }, isLoading: false, isError: false };
  mockActionsList = {
    data: { items: [{ id: 1, budActionId: 'a-1', budConcernId: 'c-1', learnerReference: 'BUD001', actionDescription: 'Follow up call', status: 'Open', dueDate: '2026-12-01', overdue: false, syncedAt: '2026-11-01T00:00:00Z' }] },
    isLoading: false,
  };
  mockBarriersList = { data: { items: [], total: 0, page: 1, pageSize: 25 }, isLoading: false, isError: false };
});

describe('InclusionConcernsReportPage', () => {
  it('blocks access for a user without the Inclusion data grant', () => {
    mockCurrentUser = { data: { role: 'admin', canViewInclusionData: false }, isLoading: false };
    renderPage();
    expect(screen.getByText('Not authorized')).toBeInTheDocument();
    expect(screen.queryByText('A wellbeing concern')).not.toBeInTheDocument();
  });

  it('lists a concern for a granted user', () => {
    renderPage();
    expect(screen.getByText('Jamie Lee')).toBeInTheDocument();
    expect(screen.getByText('Cohort A')).toBeInTheDocument();
    expect(screen.getByText('A wellbeing concern')).toBeInTheDocument();
  });

  it('expands a concern to show its description and follow-up actions', async () => {
    renderPage();
    await userEvent.click(screen.getByText('A wellbeing concern'));
    expect(screen.getByText('Some sensitive free text')).toBeInTheDocument();
    expect(screen.getByText('Follow up call')).toBeInTheDocument();
  });

  it('shows "not yet enrolled" for an application barrier with no resolved learner', async () => {
    mockBarriersList = {
      data: {
        items: [{ id: 1, budBarrierId: 1, learnerReference: null, barrier: 'Financial Difficulties', createdAtSource: '2026-10-01T00:00:00Z', lastModifiedAtSource: null, syncedAt: '2026-11-01T00:00:00Z', learnerName: null, learnerRef: null }],
        total: 1, page: 1, pageSize: 25,
      },
      isLoading: false, isError: false,
    };
    renderPage();
    await userEvent.click(screen.getByText('Application barriers'));
    expect(screen.getByText('Not yet enrolled (application stage)')).toBeInTheDocument();
    expect(screen.getByText('Financial Difficulties')).toBeInTheDocument();
  });
});
