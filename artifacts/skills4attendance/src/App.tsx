import * as React from "react";
import { Route, Switch, Router as WouterRouter } from "wouter";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/toaster";
import { TooltipProvider } from "@/components/ui/tooltip";

// App Components
import { Shell } from "@/components/shell";
import { PageLoadingSpinner } from "@/components/page-loading-spinner";
import { RequireAdmin } from "@/components/require-admin";

// Pages
import LoginPage from "@/pages/login";
const DashboardPage = React.lazy(() => import("@/pages/dashboard"));
const TutorsPage = React.lazy(() => import("@/pages/tutors/index"));
const TutorDetailPage = React.lazy(() => import("@/pages/tutors/detail"));
const TutorImportPage = React.lazy(() => import("@/pages/tutors/import"));
const UsersPage = React.lazy(() => import("@/pages/users"));
const LearnersPage = React.lazy(() => import("@/pages/learners/index"));
const LearnerDetailPage = React.lazy(() => import("@/pages/learners/detail"));
const LearnerImportPage = React.lazy(() => import("@/pages/learners/import"));
const CohortsPage = React.lazy(() => import("@/pages/cohorts/index"));
const CohortDetailPage = React.lazy(() => import("@/pages/cohorts/detail"));
const AllocationPage = React.lazy(() => import("@/pages/allocation"));
const AttendancePage = React.lazy(() => import("@/pages/attendance/index"));
const CohortSessionsPage = React.lazy(() => import("@/pages/attendance/cohort-sessions"));
const RegisterPage = React.lazy(() => import("@/pages/attendance/register"));
const CatchupFollowUpPage = React.lazy(() => import("@/pages/catchup/follow-up"));
const ReportsPage = React.lazy(() => import("@/pages/reports"));
const LearnerReportPage = React.lazy(() => import("@/pages/reports/learners"));
const CohortReportPage = React.lazy(() => import("@/pages/reports/cohorts"));
const TutorReportPage = React.lazy(() => import("@/pages/reports/tutors"));
const OrganisationReportPage = React.lazy(() => import("@/pages/reports/organisation"));
const FunctionalSkillsReportPage = React.lazy(() => import("@/pages/reports/functional-skills"));
const AbsenceReportPage = React.lazy(() => import("@/pages/reports/absence"));
const LatenessReportPage = React.lazy(() => import("@/pages/reports/lateness"));
const AttendanceHoursReportPage = React.lazy(() => import("@/pages/reports/attendance-hours"));
const RegisterCompletionReportPage = React.lazy(() => import("@/pages/reports/register-completion"));
const LastAttendanceReportPage = React.lazy(() => import("@/pages/reports/last-attendance"));
const AllocationHistoryReportPage = React.lazy(() => import("@/pages/reports/allocation-history"));
const ParticipationReportPage = React.lazy(() => import("@/pages/reports/participation"));
const EngagementRecencyReportPage = React.lazy(() => import("@/pages/reports/engagement-recency"));
const InclusionConcernsReportPage = React.lazy(() => import("@/pages/reports/inclusion-concerns"));
const AdminPage = React.lazy(() => import("@/pages/admin"));
const AuditLogPage = React.lazy(() => import("@/pages/audit-log"));
const BudSyncTrialPage = React.lazy(() => import("@/pages/bud-sync-trial"));
const AptemSyncTrialPage = React.lazy(() => import("@/pages/aptem-sync-trial"));
const AllocationReconciliationPage = React.lazy(() => import("@/pages/allocation-reconciliation"));
const TutorIdentityPage = React.lazy(() => import("@/pages/tutor-identity"));
const BudMissingSourcePage = React.lazy(() => import("@/pages/bud-missing-source"));
const BudLearnerLinkBackfillPage = React.lazy(() => import("@/pages/bud-learner-link-backfill"));
const FsRequirementImportPage = React.lazy(() => import("@/pages/functional-skills-requirements/import"));
const FsRequirementAllocationPage = React.lazy(() => import("@/pages/functional-skills-requirements/allocation"));
const FsBudSyncTrialPage = React.lazy(() => import("@/pages/fs-bud-sync-trial"));
const SettingsPage = React.lazy(() => import("@/pages/settings"));
const NotFound = React.lazy(() => import("@/pages/not-found"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedRouter() {
  return (
    <Shell>
      <React.Suspense fallback={<PageLoadingSpinner />}>
        <Switch>
          <Route path="/dashboard" component={DashboardPage} />
          <Route path="/tutors" component={TutorsPage} />
          <Route path="/tutors/import">{() => <RequireAdmin><TutorImportPage /></RequireAdmin>}</Route>
          <Route path="/tutors/:id" component={TutorDetailPage} />
          <Route path="/users">{() => <RequireAdmin><UsersPage /></RequireAdmin>}</Route>
          <Route path="/learners" component={LearnersPage} />
          <Route path="/learners/import" component={LearnerImportPage} />
          <Route path="/learners/:id" component={LearnerDetailPage} />
          <Route path="/cohorts" component={CohortsPage} />
          <Route path="/cohorts/:id" component={CohortDetailPage} />
          <Route path="/allocation">{() => <RequireAdmin><AllocationPage /></RequireAdmin>}</Route>
          <Route path="/attendance" component={AttendancePage} />
          <Route path="/attendance/cohorts/:id" component={CohortSessionsPage} />
          <Route path="/attendance/:id" component={RegisterPage} />
          <Route path="/catchup/follow-up" component={CatchupFollowUpPage} />
          <Route path="/reports" component={ReportsPage} />
          <Route path="/reports/learners" component={LearnerReportPage} />
          <Route path="/reports/cohorts" component={CohortReportPage} />
          <Route path="/reports/tutors" component={TutorReportPage} />
          <Route path="/reports/organisation" component={OrganisationReportPage} />
          <Route path="/reports/functional-skills" component={FunctionalSkillsReportPage} />
          <Route path="/reports/absence" component={AbsenceReportPage} />
          <Route path="/reports/lateness" component={LatenessReportPage} />
          <Route path="/reports/attendance-hours" component={AttendanceHoursReportPage} />
          <Route path="/reports/register-completion" component={RegisterCompletionReportPage} />
          <Route path="/reports/last-attendance" component={LastAttendanceReportPage} />
          <Route path="/reports/allocation-history" component={AllocationHistoryReportPage} />
          <Route path="/reports/participation" component={ParticipationReportPage} />
          <Route path="/reports/engagement-recency" component={EngagementRecencyReportPage} />
          <Route path="/reports/inclusion-concerns" component={InclusionConcernsReportPage} />
          <Route path="/admin">{() => <RequireAdmin><AdminPage /></RequireAdmin>}</Route>
          <Route path="/audit-log">{() => <RequireAdmin><AuditLogPage /></RequireAdmin>}</Route>
          <Route path="/bud-sync-trial">{() => <RequireAdmin><BudSyncTrialPage /></RequireAdmin>}</Route>
          <Route path="/aptem-sync-trial">{() => <RequireAdmin><AptemSyncTrialPage /></RequireAdmin>}</Route>
          <Route path="/allocation-reconciliation">{() => <RequireAdmin><AllocationReconciliationPage /></RequireAdmin>}</Route>
          <Route path="/tutor-identity">{() => <RequireAdmin><TutorIdentityPage /></RequireAdmin>}</Route>
          <Route path="/bud-missing-source">{() => <RequireAdmin><BudMissingSourcePage /></RequireAdmin>}</Route>
          <Route path="/bud-learner-link-backfill">{() => <RequireAdmin><BudLearnerLinkBackfillPage /></RequireAdmin>}</Route>
          <Route path="/functional-skills-requirements/import">{() => <RequireAdmin><FsRequirementImportPage /></RequireAdmin>}</Route>
          <Route path="/functional-skills-requirements/allocation">{() => <RequireAdmin><FsRequirementAllocationPage /></RequireAdmin>}</Route>
          <Route path="/fs-bud-sync-trial">{() => <RequireAdmin><FsBudSyncTrialPage /></RequireAdmin>}</Route>
          <Route path="/settings">{() => <RequireAdmin><SettingsPage /></RequireAdmin>}</Route>
          <Route path="/" component={() => {
            window.location.href = "/dashboard";
            return null;
          }} />
          <Route component={NotFound} />
        </Switch>
      </React.Suspense>
    </Shell>
  );
}

function AppRouter() {
  return (
    <Switch>
      <Route path="/login" component={LoginPage} />
      <Route component={ProtectedRouter} />
    </Switch>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, "")}>
          <AppRouter />
        </WouterRouter>
        <Toaster />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
