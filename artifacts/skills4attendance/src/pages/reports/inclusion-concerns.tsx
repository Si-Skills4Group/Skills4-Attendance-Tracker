import * as React from "react";
import {
  useListInclusionConcerns,
  useListInclusionConcernActions,
  useListInclusionApplicationBarriers,
  type InclusionConcern,
} from "@workspace/api-client-react";
import { Breadcrumbs } from "@/components/breadcrumbs";
import { RequireInclusionAccess } from "@/components/require-inclusion-access";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useDebounce } from "@/hooks/use-debounce";
import { Loader2, HeartHandshake, ChevronDown, ChevronRight } from "lucide-react";
import { format } from "date-fns";

const PAGE_SIZE = 25;
const allValue = "__all__";

function InclusionConcernsReportPage() {
  return (
    <RequireInclusionAccess>
      <div className="p-6 md:p-8 max-w-7xl mx-auto w-full">
        <Breadcrumbs items={[{ label: "Reports", href: "/reports" }, { label: "Inclusion Concerns" }]} />

        <div className="mb-4 page-transition-enter">
          <h1 className="text-3xl font-bold tracking-tight text-foreground flex items-center gap-2">
            <HeartHandshake className="w-7 h-7 text-primary" /> Inclusion Concerns
          </h1>
          <p className="text-muted-foreground mt-1">
            Wellbeing and safeguarding concerns, their follow-up actions, and barriers flagged at the application
            stage. Contains sensitive free-text data -- visible only to people explicitly granted access.
          </p>
        </div>

        <Tabs defaultValue="concerns">
          <TabsList>
            <TabsTrigger value="concerns">Concerns</TabsTrigger>
            <TabsTrigger value="barriers">Application barriers</TabsTrigger>
          </TabsList>
          <TabsContent value="concerns">
            <ConcernsTab />
          </TabsContent>
          <TabsContent value="barriers">
            <BarriersTab />
          </TabsContent>
        </Tabs>
      </div>
    </RequireInclusionAccess>
  );
}

function ConcernsTab() {
  const [search, setSearch] = React.useState("");
  const debouncedSearch = useDebounce(search, 300);
  const [status, setStatus] = React.useState(allValue);
  const [severity, setSeverity] = React.useState(allValue);
  const [page, setPage] = React.useState(1);
  const [expandedId, setExpandedId] = React.useState<number | null>(null);

  React.useEffect(() => {
    setPage(1);
  }, [debouncedSearch, status, severity]);

  const { data, isLoading, isError } = useListInclusionConcerns({
    learnerReference: debouncedSearch || undefined,
    status: status !== allValue ? status : undefined,
    severity: severity !== allValue ? severity : undefined,
    page,
    pageSize: PAGE_SIZE,
  });

  return (
    <>
      <Card className="shadow-sm my-4">
        <CardContent className="p-4 flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <Label htmlFor="concern-search" className="text-xs text-muted-foreground">Learner reference</Label>
            <Input
              id="concern-search"
              className="w-48 h-9"
              placeholder="e.g. BUD000123456"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">Status</Label>
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger className="w-36 h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={allValue}>All statuses</SelectItem>
                <SelectItem value="Open">Open</SelectItem>
                <SelectItem value="Closed">Closed</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">Severity</Label>
            <Select value={severity} onValueChange={setSeverity}>
              <SelectTrigger className="w-36 h-9"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={allValue}>All severities</SelectItem>
                <SelectItem value="High">High</SelectItem>
                <SelectItem value="Medium">Medium</SelectItem>
                <SelectItem value="Low">Low</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="flex justify-center p-12"><Loader2 className="w-8 h-8 animate-spin text-primary" /></div>
      ) : isError ? (
        <Card className="shadow-sm"><CardContent className="p-8 text-center text-muted-foreground">Could not load Inclusion concerns.</CardContent></Card>
      ) : (
        <Card className="shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <Table>
              <TableHeader className="bg-muted/30">
                <TableRow>
                  <TableHead className="w-8" />
                  <TableHead>Learner</TableHead>
                  <TableHead>Cohort</TableHead>
                  <TableHead>Title</TableHead>
                  <TableHead>Severity</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Open actions</TableHead>
                  <TableHead className="text-right">Overdue</TableHead>
                  <TableHead>Last updated</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data?.items.length === 0 ? (
                  <TableRow><TableCell colSpan={9} className="text-center p-8 text-muted-foreground">No concerns match these filters.</TableCell></TableRow>
                ) : (
                  data?.items.map((concern) => (
                    <ConcernRow
                      key={concern.id}
                      concern={concern}
                      expanded={expandedId === concern.id}
                      onToggle={() => setExpandedId(expandedId === concern.id ? null : concern.id)}
                    />
                  ))
                )}
              </TableBody>
            </Table>
          </div>
          {data && data.total > 0 && (
            <div className="flex items-center justify-between border-t px-4 py-3 bg-muted/10">
              <div className="text-sm text-muted-foreground">
                Showing {(page - 1) * PAGE_SIZE + 1} to {Math.min(page * PAGE_SIZE, data.total)} of {data.total}
              </div>
              <div className="flex items-center space-x-2">
                <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page === 1}>Previous</Button>
                <div className="text-sm font-medium px-2">{page}</div>
                <Button variant="outline" size="sm" onClick={() => setPage((p) => p + 1)} disabled={page * PAGE_SIZE >= data.total}>Next</Button>
              </div>
            </div>
          )}
        </Card>
      )}
    </>
  );
}

function ConcernRow({
  concern,
  expanded,
  onToggle,
}: {
  concern: InclusionConcern;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <React.Fragment>
      <TableRow className="cursor-pointer" onClick={onToggle}>
        <TableCell>{expanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}</TableCell>
        <TableCell>
          <div className="font-medium">{concern.learnerName ?? "Unmatched learner"}</div>
          <div className="text-xs text-muted-foreground">{concern.learnerReference}</div>
        </TableCell>
        <TableCell>{concern.cohortName ?? "—"}</TableCell>
        <TableCell className="max-w-xs truncate">{concern.title ?? "—"}</TableCell>
        <TableCell><Badge variant="outline">{concern.severity ?? "—"}</Badge></TableCell>
        <TableCell><Badge variant={concern.status === "Open" ? "default" : "secondary"}>{concern.status ?? "—"}</Badge></TableCell>
        <TableCell className="text-right">{concern.openActions ?? 0}</TableCell>
        <TableCell className="text-right">{concern.overdueActions ?? 0}</TableCell>
        <TableCell className="text-xs text-muted-foreground">
          {concern.lastModifiedAtSource ? format(new Date(concern.lastModifiedAtSource), "d MMM yyyy") : "—"}
        </TableCell>
      </TableRow>
      {expanded && (
        <TableRow>
          <TableCell colSpan={9} className="bg-muted/10 p-4">
            <p className="text-sm text-foreground mb-3 whitespace-pre-wrap">{concern.description ?? "No description recorded."}</p>
            {concern.status !== "Open" && concern.closedReason && (
              <p className="text-sm text-muted-foreground mb-3"><strong>Closed reason:</strong> {concern.closedReason}</p>
            )}
            <ConcernActions concernId={concern.id} />
          </TableCell>
        </TableRow>
      )}
    </React.Fragment>
  );
}

function ConcernActions({ concernId }: { concernId: number }) {
  const { data, isLoading } = useListInclusionConcernActions(concernId);

  if (isLoading) {
    return <Loader2 className="w-4 h-4 animate-spin text-muted-foreground" />;
  }
  if (!data?.items.length) {
    return <p className="text-xs text-muted-foreground">No follow-up actions recorded.</p>;
  }

  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Follow-up actions</p>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Description</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Due date</TableHead>
            <TableHead>Overdue</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.items.map((action) => (
            <TableRow key={action.id}>
              <TableCell>{action.actionDescription ?? "—"}</TableCell>
              <TableCell>{action.status ?? "—"}</TableCell>
              <TableCell>{action.dueDate ? format(new Date(action.dueDate), "d MMM yyyy") : "—"}</TableCell>
              <TableCell>{action.overdue ? <Badge variant="destructive">Overdue</Badge> : "—"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function BarriersTab() {
  const [search, setSearch] = React.useState("");
  const debouncedSearch = useDebounce(search, 300);
  const [page, setPage] = React.useState(1);

  React.useEffect(() => {
    setPage(1);
  }, [debouncedSearch]);

  const { data, isLoading, isError } = useListInclusionApplicationBarriers({
    learnerReference: debouncedSearch || undefined,
    page,
    pageSize: PAGE_SIZE,
  });

  return (
    <>
      <Card className="shadow-sm my-4">
        <CardContent className="p-4 flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <Label htmlFor="barrier-search" className="text-xs text-muted-foreground">Learner reference</Label>
            <Input
              id="barrier-search"
              className="w-48 h-9"
              placeholder="e.g. BUD000123456"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <div className="flex justify-center p-12"><Loader2 className="w-8 h-8 animate-spin text-primary" /></div>
      ) : isError ? (
        <Card className="shadow-sm"><CardContent className="p-8 text-center text-muted-foreground">Could not load application barriers.</CardContent></Card>
      ) : (
        <Card className="shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <Table>
              <TableHeader className="bg-muted/30">
                <TableRow>
                  <TableHead>Learner</TableHead>
                  <TableHead>Barrier</TableHead>
                  <TableHead>Raised</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data?.items.length === 0 ? (
                  <TableRow><TableCell colSpan={3} className="text-center p-8 text-muted-foreground">No application barriers match these filters.</TableCell></TableRow>
                ) : (
                  data?.items.map((barrier) => (
                    <TableRow key={barrier.id}>
                      <TableCell>
                        {barrier.learnerName ? (
                          <>
                            <div className="font-medium">{barrier.learnerName}</div>
                            <div className="text-xs text-muted-foreground">{barrier.learnerReference}</div>
                          </>
                        ) : (
                          <span className="text-muted-foreground">Not yet enrolled (application stage)</span>
                        )}
                      </TableCell>
                      <TableCell><Badge variant="outline">{barrier.barrier ?? "Not specified"}</Badge></TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {barrier.createdAtSource ? format(new Date(barrier.createdAtSource), "d MMM yyyy") : "—"}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
          {data && data.total > 0 && (
            <div className="flex items-center justify-between border-t px-4 py-3 bg-muted/10">
              <div className="text-sm text-muted-foreground">
                Showing {(page - 1) * PAGE_SIZE + 1} to {Math.min(page * PAGE_SIZE, data.total)} of {data.total}
              </div>
              <div className="flex items-center space-x-2">
                <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page === 1}>Previous</Button>
                <div className="text-sm font-medium px-2">{page}</div>
                <Button variant="outline" size="sm" onClick={() => setPage((p) => p + 1)} disabled={page * PAGE_SIZE >= data.total}>Next</Button>
              </div>
            </div>
          )}
        </Card>
      )}
    </>
  );
}

export default InclusionConcernsReportPage;
