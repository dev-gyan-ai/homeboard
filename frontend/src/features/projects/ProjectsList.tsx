import { Link } from "@tanstack/react-router";
import { createColumnHelper, tableFeatures, useTable } from "@tanstack/react-table";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatMoney } from "@/lib/money";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { contractValueOf, type Project } from "./options";
import { ProjectPeopleCell } from "./people/ProjectPeopleCell";
import { ProjectAddress } from "./ProjectAddress";
import { ProjectStatusBadge } from "./ProjectStatusBadge";

const linkClass =
  "inline-flex min-h-11 max-w-full min-w-0 items-center font-medium text-foreground underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/** The contract value cell: formatted from the API string; "—" when absent or not set (AC9). */
function ContractValue({ project }: { project: Project }) {
  const money = contractValueOf(project);
  if (!money.visible || money.value === null) {
    return <span className="text-muted-foreground">—</span>;
  }
  return <span className="tabular-nums">{formatMoney(money.value)}</span>;
}

function ProjectNameLink({ project }: { project: Project }) {
  return (
    <Link to="/projects/$projectId" params={{ projectId: project.id }} className={linkClass}>
      <span className="min-w-0 [overflow-wrap:anywhere]">{project.name}</span>
    </Link>
  );
}

const features = tableFeatures({});
const helper = createColumnHelper<typeof features, Project>();

const baseColumns = [
  helper.accessor("name", {
    header: "Name",
    cell: (info) => <ProjectNameLink project={info.row.original} />,
  }),
  helper.accessor("number", { header: "Number" }),
  helper.display({
    id: "address",
    header: "Address",
    cell: (info) => <ProjectAddress address={info.row.original.address} />,
  }),
  helper.accessor("status", {
    header: "Status",
    cell: (info) => <ProjectStatusBadge status={info.row.original.status} />,
  }),
];

const moneyColumn = helper.display({
  id: "contract_value",
  header: "Contract value",
  cell: (info) => <ContractValue project={info.row.original} />,
});

const peopleColumn = helper.display({
  id: "team",
  header: "Team",
  cell: (info) => <ProjectPeopleCell project={info.row.original} />,
});

// Module scope keeps the column arrays stable between renders.
const COLUMNS_WITH_MONEY = helper.columns([...baseColumns, moneyColumn, peopleColumn]);
const COLUMNS_WITHOUT_MONEY = helper.columns([...baseColumns, peopleColumn]);

function ProjectsTable({ projects, showMoney }: { projects: Project[]; showMoney: boolean }) {
  const table = useTable({
    features,
    columns: showMoney ? COLUMNS_WITH_MONEY : COLUMNS_WITHOUT_MONEY,
    data: projects,
    getRowId: (row) => row.id,
  });
  return (
    <Table>
      <TableHeader>
        {table.getHeaderGroups().map((group) => (
          <TableRow key={group.id}>
            {group.headers.map((header) => (
              <TableHead key={header.id} scope="col">
                {header.isPlaceholder ? null : <table.FlexRender header={header} />}
              </TableHead>
            ))}
          </TableRow>
        ))}
      </TableHeader>
      <TableBody>
        {table.getRowModel().rows.map((row) => (
          <TableRow key={row.id}>
            {row.getAllCells().map((cell) => (
              <TableCell key={cell.id} className="align-top whitespace-normal">
                <table.FlexRender cell={cell} />
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function ProjectCards({ projects, showMoney }: { projects: Project[]; showMoney: boolean }) {
  return (
    <ul className="flex flex-col gap-3" aria-label="Projects">
      {projects.map((project) => (
        <li key={project.id} className="flex min-w-0 flex-col gap-2 rounded-xl border p-4">
          <ProjectNameLink project={project} />
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span>{project.number}</span>
            <ProjectStatusBadge status={project.status} />
          </div>
          <ProjectAddress address={project.address} className="text-sm" />
          {showMoney ? (
            <p className="text-sm">
              <span className="text-muted-foreground">Contract value: </span>
              <ContractValue project={project} />
            </p>
          ) : null}
          <p className="text-sm">
            <span className="text-muted-foreground">Team: </span>
            <ProjectPeopleCell project={project} />
          </p>
        </li>
      ))}
    </ul>
  );
}

/**
 * The projects as a table from `md` up and as cards below it (AC5, AC12). The contract value
 * column only exists for roles with `financials.view`; each value is shown only when the API
 * sent its key (AC9).
 */
export function ProjectsList({ projects, showMoney }: { projects: Project[]; showMoney: boolean }) {
  const desktop = useMediaQuery(DESKTOP_QUERY);
  return desktop ? (
    <ProjectsTable projects={projects} showMoney={showMoney} />
  ) : (
    <ProjectCards projects={projects} showMoney={showMoney} />
  );
}
