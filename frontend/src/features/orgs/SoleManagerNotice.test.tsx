import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { ApiError } from "@/api/errors";
import { SoleManagerNotice } from "./SoleManagerNotice";
import { soleManagerProjects } from "./soleManager";

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    to,
    params,
    hash,
    children,
  }: {
    to: string;
    params: { projectId: string };
    hash: string;
    children: ReactNode;
  }) => <a href={`${to.replace("$projectId", params.projectId)}#${hash}`}>{children}</a>,
}));

const KITCHEN = "0198f0a0-0000-7000-8000-000000000201";
const BATH = "0198f0a0-0000-7000-8000-000000000202";

function conflict(details: { field?: string; message: string }[]): ApiError {
  return new ApiError({
    status: 409,
    message: "conflict",
    code: "sole_project_manager",
    body: {
      error: {
        code: "sole_project_manager",
        message: "x",
        request_id: "r",
        details: details.map((d) => ({ ...d, code: "sole_project_manager" })),
      },
    },
  });
}

describe("sole project manager notice (S1-015 AC6)", () => {
  it("lists each project as a link to its team section", () => {
    render(
      <SoleManagerNotice
        error={conflict([
          { field: KITCHEN, message: "Kitchen remodel" },
          { field: BATH, message: "Bath" },
        ])}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("only Owner or Project Manager");
    expect(screen.getByRole("link", { name: "Kitchen remodel" })).toHaveAttribute(
      "href",
      `/projects/${KITCHEN}#project-team-heading`,
    );
    expect(screen.getByRole("link", { name: "Bath" })).toHaveAttribute(
      "href",
      `/projects/${BATH}#project-team-heading`,
    );
  });

  it("ignores details whose field is not a project id", () => {
    expect(soleManagerProjects(conflict([{ field: "../x", message: "Bad" }]))).toEqual([]);
  });

  it("renders nothing for other errors", () => {
    const other = new ApiError({ status: 422, message: "x", code: "last_owner", body: null });
    const { container } = render(<SoleManagerNotice error={other} />);
    expect(container).toBeEmptyDOMElement();
    expect(soleManagerProjects(new Error("boom"))).toBeNull();
  });
});
