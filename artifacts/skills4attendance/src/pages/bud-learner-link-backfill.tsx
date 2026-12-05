import * as React from "react";
import {
  useGetCurrentUser,
  useGetBudLearnerLinkBackfillStatus,
  getGetBudLearnerLinkBackfillStatusQueryKey,
  useRunBudLearnerLinkBackfill,
} from "@workspace/api-client-react";
import { useQueryClient } from "@tanstack/react-query";
import { Breadcrumbs } from "@/components/breadcrumbs";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/hooks/use-toast";
import { getErrorMessage } from "@/lib/errors";
import { Loader2, Link2, AlertTriangle, Info } from "lucide-react";
import { format } from "date-fns";

export default function BudLearnerLinkBackfillPage() {
  const { data: user } = useGetCurrentUser();
  const isAdmin = user?.role === "admin";
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const queryKey = getGetBudLearnerLinkBackfillStatusQueryKey();
  const { data, isLoading, isError } = useGetBudLearnerLinkBackfillStatus({
    query: { enabled: isAdmin, queryKey },
  });

  const runMutation = useRunBudLearnerLinkBackfill({
    mutation: {
      onSuccess: (result) => {
        toast({ title: "Backfill complete", description: `${result.status.lastCreatedCount ?? 0} learner(s) linked.` });
        queryClient.setQueryData(queryKey, result);
      },
      onError: (err) => {
        toast({ title: "Backfill failed", description: getErrorMessage(err), variant: "destructive" });
        queryClient.invalidateQueries({ queryKey });
      },
    },
  });

  if (user && !isAdmin) {
    return (
      <div className="p-6 md:p-8 max-w-7xl mx-auto w-full">
        <Breadcrumbs items={[{ label: "Admin", href: "/admin" }, { label: "Bud Learner Link Backfill" }]} />
        <Card className="shadow-sm"><CardContent className="p-8 text-center text-muted-foreground">Administrator access required.</CardContent></Card>
      </div>
    );
  }

  const status = data?.status;

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto w-full">
      <Breadcrumbs items={[{ label: "Admin", href: "/admin" }, { label: "Bud Learner Link Backfill" }]} />
      <div className="mb-6 flex items-start justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-foreground flex items-center gap-2">
            <Link2 className="w-7 h-7 text-primary" /> Bud Learner Link Backfill
          </h1>
          <p className="text-muted-foreground mt-1 max-w-3xl">
            A matched learner only gets Bud status-change detection (e.g. moving to On Break or Withdrawn) once an
            acceptance baseline exists for them -- normally created the first time their profile update is reviewed
            and committed. That review step has no screen anywhere in this app, so most already-matched learners
            have never had one, which silently blocks status detection for them. This creates the missing baseline
            directly from Bud's current data for every learner it's missing for -- it never changes a learner's own
            name, email, mobile, ULN, programme, or status.
          </p>
        </div>
        <Button onClick={() => runMutation.mutate()} disabled={runMutation.isPending || (data?.eligibleCount ?? 0) === 0}>
          {runMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Link2 className="w-4 h-4 mr-2" />}
          Run backfill
        </Button>
      </div>

      {status && (
        <Card className="shadow-sm mb-3 bg-muted/20">
          <CardContent className="p-4 text-sm text-muted-foreground">
            <p>
              Last successful run:{" "}
              {status.lastSucceededAt ? format(new Date(status.lastSucceededAt), "d MMM yyyy HH:mm:ss") : "never run yet"}
              {status.lastSucceededAt && <> ({status.lastCreatedCount ?? 0} learner(s) linked)</>}.
            </p>
            {status.lastError && (
              <p className="mt-1 flex items-start gap-2 text-rose-600 dark:text-rose-400">
                <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                <span>
                  Last attempt ({status.lastAttemptedAt ? format(new Date(status.lastAttemptedAt), "d MMM yyyy HH:mm:ss") : "unknown time"}) failed: {status.lastError}.
                  The last successful run's results above have not been discarded.
                </span>
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <Card className="shadow-sm mb-6 bg-muted/20">
        <CardContent className="p-4 text-sm text-muted-foreground flex items-start gap-2">
          <Info className="w-4 h-4 mt-0.5 shrink-0" />
          <p>
            {isLoading
              ? "Checking the current Bud source for learners missing a link..."
              : `${data?.eligibleCount ?? 0} matched learner(s) currently have no link, recomputed fresh against the current Bud source.`}
          </p>
        </CardContent>
      </Card>

      <Card className="shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Learners awaiting a link</CardTitle>
          <CardDescription>Up to the first 20, for a sanity check before running the backfill.</CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex justify-center p-8"><Loader2 className="w-6 h-6 animate-spin text-primary" /></div>
          ) : isError || !data ? (
            <p className="text-center text-muted-foreground p-8">Could not load the backfill candidates.</p>
          ) : data.sample.length === 0 ? (
            <p className="text-center text-muted-foreground p-8">No learners are currently missing a link.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Learner</TableHead>
                  <TableHead>Learner ref</TableHead>
                  <TableHead>Bud plan id</TableHead>
                  <TableHead>Current Bud status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.sample.map((c) => (
                  <TableRow key={c.internalLearnerId}>
                    <TableCell className="font-medium">
                      {c.firstName || c.lastName ? `${c.firstName ?? ""} ${c.lastName ?? ""}`.trim() : `Learner #${c.internalLearnerId}`}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">{c.learnerRef ?? "—"}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{c.budLearningPlanId}</TableCell>
                    <TableCell>{c.currentStatusDesc ?? "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
