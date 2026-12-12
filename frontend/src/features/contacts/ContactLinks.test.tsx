import { render, screen } from "@testing-library/react";
import { EmailLink, PhoneLink } from "./ContactLinks";
import { mailtoHref } from "./mailto";

describe("contact links (S1-002 review A1)", () => {
  it("keeps an ordinary address readable", () => {
    expect(mailtoHref("dana@example.com")).toBe("mailto:dana@example.com");
  });

  it("encodes characters that would add mail headers", () => {
    const href = mailtoHref("a?cc=evil@x.com");
    expect(href).toBe("mailto:a%3Fcc%3Devil@x.com");
    expect(href).not.toContain("?");
    expect(mailtoHref("a&bcc=b@x.com")).not.toContain("&");
  });

  it("renders the encoded href and a phone href of digits only", () => {
    render(
      <>
        <EmailLink email="a?cc=evil@x.com" />
        <PhoneLink phone="(555) 010-2000?x=1" />
      </>,
    );
    expect(screen.getByRole("link", { name: "a?cc=evil@x.com" })).toHaveAttribute(
      "href",
      "mailto:a%3Fcc%3Devil@x.com",
    );
    expect(screen.getByRole("link", { name: /555/ })).toHaveAttribute("href", "tel:55501020001");
  });
});
