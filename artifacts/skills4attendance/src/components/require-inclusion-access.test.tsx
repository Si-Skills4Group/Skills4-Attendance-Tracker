import { describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import { renderWithQueryClient } from '@/test/test-utils';
import { RequireInclusionAccess } from './require-inclusion-access';

let mockCurrentUser: { data: any; isLoading: boolean };

vi.mock('@workspace/api-client-react', () => ({
  useGetCurrentUser: () => mockCurrentUser,
}));

describe('RequireInclusionAccess', () => {
  it('shows a loading state while the current user is still loading', () => {
    mockCurrentUser = { data: undefined, isLoading: true };
    renderWithQueryClient(<RequireInclusionAccess><div>Inclusion-only content</div></RequireInclusionAccess>);
    expect(screen.queryByText('Inclusion-only content')).not.toBeInTheDocument();
    expect(document.querySelector('.animate-spin')).toBeInTheDocument();
  });

  it('renders the protected content for a user who has been granted access', () => {
    mockCurrentUser = { data: { role: 'tutor', canViewInclusionData: true }, isLoading: false };
    renderWithQueryClient(<RequireInclusionAccess><div>Inclusion-only content</div></RequireInclusionAccess>);
    expect(screen.getByText('Inclusion-only content')).toBeInTheDocument();
  });

  it('shows a clean "not authorized" state for an admin without the grant, without rendering the protected content', () => {
    mockCurrentUser = { data: { role: 'admin', canViewInclusionData: false }, isLoading: false };
    renderWithQueryClient(<RequireInclusionAccess><div>Inclusion-only content</div></RequireInclusionAccess>);
    expect(screen.queryByText('Inclusion-only content')).not.toBeInTheDocument();
    expect(screen.getByText('Not authorized')).toBeInTheDocument();
  });
});
