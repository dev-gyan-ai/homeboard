import { addressOneLine, mapsUrl } from "./maps";

describe("mapsUrl (S1-008 AC5)", () => {
  it("builds a Google Maps search link from the one-line address", () => {
    const address = { street: "12 Oak St", city: "Springfield", state: "IL", postal_code: "62701" };
    expect(addressOneLine(address)).toBe("12 Oak St, Springfield, IL 62701");
    expect(mapsUrl(address)).toBe(
      "https://www.google.com/maps/search/?api=1&query=12%20Oak%20St%2C%20Springfield%2C%20IL%2062701",
    );
  });

  it("skips blank parts", () => {
    expect(
      addressOneLine({ street: null, city: "Springfield", state: " ", postal_code: null }),
    ).toBe("Springfield");
    expect(addressOneLine({ state: "IL", postal_code: "62701" })).toBe("IL 62701");
  });

  it("encodes characters that would break the URL", () => {
    expect(mapsUrl({ street: "5 A&B Rd #2" })).toBe(
      "https://www.google.com/maps/search/?api=1&query=5%20A%26B%20Rd%20%232",
    );
  });

  it("is null when the address is empty", () => {
    expect(mapsUrl({})).toBeNull();
    expect(mapsUrl({ street: " ", city: null, state: null, postal_code: null })).toBeNull();
  });
});
