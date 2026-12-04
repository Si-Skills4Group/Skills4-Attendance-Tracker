import { describe, expect, it, vi, beforeEach } from 'vitest';
import { screen } from '@testing-library/react';
import { renderWithQueryClient } from '@/test/test-utils';
import UsersPage from './users';

let mockCurrentUser: any;
let mockUsers: any;

vi.mock('@workspace/api-client-react', () => {
  const mutationStub = () => ({ mutate: vi.fn(), isPending: false });
  return {
    useGetCurrentUser: () => mockCurrentUser,
    useListTutors: () => ({ data: [] }),
    useListUsers: () => mockUsers,
    useProvisionUser: mutationStub,
    useActivateUser: mutationStub,
    useDeactivateUser: mutationStub,
    useChangeUserRole: mutationStub,
    useChangeInclusionAccess: mutationStub,
    useLinkUserTutor: mutationStub,
  };
});

const TUTOR_USER = {
  id: 1, firstName: 'Tam', lastName: 'Tutor', email: 'tam@example.com', role: 'tutor',
  active: true, tutorId: null, canViewInclusionData: false,
};

beforeEach(() => {
  mockUsers = { data: [TUTOR_USER], isLoading: false };
});

describe('UsersPage', () => {
  it('hides the Inclusion data access column for an admin who is not the Data Protection Officer', () => {
    mockCurrentUser = { data: { role: 'admin', isInclusionDataOfficer: false } };
    renderWithQueryClient(<UsersPage />);
    expect(screen.queryByText('Inclusion data access')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Inclusion data access')).not.toBeInTheDocument();
  });

  it('shows the Inclusion data access toggle for the Data Protection Officer', () => {
    mockCurrentUser = { data: { role: 'admin', isInclusionDataOfficer: true } };
    renderWithQueryClient(<UsersPage />);
    expect(screen.getByText('Inclusion data access')).toBeInTheDocument();
    expect(screen.getByLabelText('Inclusion data access')).toBeInTheDocument();
  });
});
