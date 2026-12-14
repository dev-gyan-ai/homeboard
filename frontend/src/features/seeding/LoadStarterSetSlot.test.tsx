import { screen } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { TEMPLATES } from "@/features/estimates/templates/testData";

const COST_CODES = "/api/v1/catalog/cost-codes";
const ITEMS = "/api/v1/catalog/items";

function stubEmpty() {
  stubApi({
    [`GET ${COST_CODES}`]: () => jsonResponse([]),
    [`GET ${ITEMS}`]: () => jsonResponse({ items: [], next_cursor: null, total_count: 0 }),
    [`GET ${TEMPLATES}`]: () => jsonResponse({ items: [], next_cursor: null }),
  });
}

async function openCostCodes(role: BuilderRole) {
  stubEmpty();
  renderRoute("/catalog/cost-codes", signedInAs(role));
  await screen.findByText("No cost codes yet");
}

describe("LoadStarterSetSlot (S2-012 AC10)", () => {
  it("shows the owner a link to the starter sets on the cost codes empty state", async () => {
    await openCostCodes("owner");
    const link = screen.getByRole("link", { name: "Load starter set" });
    expect(link).toHaveAttribute("href", "/catalog/starter-sets");
    expect(link).toHaveClass("min-h-11");
  });

  it.each(["project_manager", "office"] as const)(
    "shows %s the explanation instead of a link",
    async (role) => {
      await openCostCodes(role);
      expect(screen.getByText("Ask the owner to load the starter set.")).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Load starter set" })).not.toBeInTheDocument();
    },
  );

  it("shows the owner the link on the items empty state", async () => {
    stubEmpty();
    renderRoute("/catalog/items", signedInAs("owner"));
    await screen.findByText("No catalog items yet");
    expect(screen.getByRole("link", { name: "Load starter set" })).toHaveAttribute(
      "href",
      "/catalog/starter-sets",
    );
  });

  it("shows the owner the link on the templates empty state", async () => {
    stubEmpty();
    renderRoute("/estimates/templates", signedInAs("owner"));
    expect(await screen.findByRole("link", { name: "Load starter set" })).toHaveAttribute(
      "href",
      "/catalog/starter-sets",
    );
  });

  it("shows the project manager the explanation on the templates empty state", async () => {
    stubEmpty();
    renderRoute("/estimates/templates", signedInAs("project_manager"));
    expect(await screen.findByText("Ask the owner to load the starter set.")).toBeInTheDocument();
  });
});
