import { render, screen } from "@testing-library/react";
import { makeProject } from "@/test/projects";
import { ProjectPeopleCell } from "./ProjectPeopleCell";
import { teamNamesText } from "./teamNames";

const person = (n: number, name: string) => ({
  id: `0198f0a0-0000-7000-8000-00000000010${String(n)}`,
  name,
});

describe("project people cell (AC9)", () => {
  it("shows client names, then at most three team names and +N", () => {
    render(
      <ProjectPeopleCell
        project={makeProject({
          people: {
            client_names: ["Dana Homeowner", "Old Client"],
            team: [
              person(1, "Ada"),
              person(2, "Bo"),
              person(3, "Cy"),
              person(4, "Di"),
              person(5, "Ed"),
            ],
          },
        })}
      />,
    );
    expect(screen.getByText("Clients:")).toBeInTheDocument();
    expect(screen.getByText("Dana Homeowner, Old Client")).toBeInTheDocument();
    expect(screen.getByText("Ada, Bo, Cy +2")).toBeInTheDocument();
  });

  it("says when nobody is on the team", () => {
    render(<ProjectPeopleCell project={makeProject({ people: { client_names: [], team: [] } })} />);
    expect(screen.getByText("No team yet")).toBeInTheDocument();
    expect(screen.queryByText(/Client/)).not.toBeInTheDocument();
  });

  it("formats team names", () => {
    expect(teamNamesText([])).toBe("");
    expect(teamNamesText(["Ada", "Bo", "Cy"])).toBe("Ada, Bo, Cy");
    expect(teamNamesText(["Ada", "Bo", "Cy", "Di"])).toBe("Ada, Bo, Cy +1");
  });
});
