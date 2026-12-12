import { ACCEPT_ATTRIBUTE, checkFile, extensionOf, MAX_FILE_BYTES } from "./types";

const file = (name: string, type = "", size = 1000) => ({ name, type, size });

describe("upload checks before upload (S1-011 AC3)", () => {
  it.each([
    ["plans.pdf", "application/pdf"],
    ["Plans.PDF", ""],
    ["photo.heic", ""],
    ["photo.HEIC", "image/heic"],
    ["IMG_1.jpeg", "image/jpeg"],
    ["budget.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    ["list.csv", "application/vnd.ms-excel"],
    ["notes.txt", "text/plain"],
    ["site.dwg", "application/octet-stream"],
    ["bundle.zip", "application/x-zip-compressed"],
    ["scan.tiff", "image/tiff"],
  ])("accepts %s (%s)", (name, type) => {
    expect(checkFile(file(name, type))).toBeNull();
  });

  it("accepts exactly 100 MB and refuses one byte more, naming the file and the limit", () => {
    expect(checkFile(file("big.pdf", "application/pdf", MAX_FILE_BYTES))).toBeNull();
    expect(checkFile(file("big.pdf", "application/pdf", MAX_FILE_BYTES + 1))).toBe(
      "big.pdf is larger than 100 MB.",
    );
  });

  it.each([
    ["setup.exe", "application/x-msdownload"],
    ["run.sh", "text/x-sh"],
    ["app.js", "text/javascript"],
    ["logo.svg", "image/svg+xml"],
    ["page.html", "text/html"],
    ["macro.bat", ""],
  ])("refuses %s", (name, type) => {
    expect(checkFile(file(name, type))).toBe(`${name}: this type of file can't be uploaded.`);
  });

  it("refuses a declared type that doesn't match the extension", () => {
    expect(checkFile(file("invoice.pdf", "application/x-msdownload"))).toBe(
      "invoice.pdf doesn't look like a .pdf file.",
    );
    expect(checkFile(file("photo.jpg", "image/svg+xml"))).toBe(
      "photo.jpg doesn't look like a .jpg file.",
    );
    expect(checkFile(file("photo.png", "text/html"))).toBe(
      "photo.png doesn't look like a .png file.",
    );
  });

  it("refuses names without a type, empty files and names over 255 characters", () => {
    expect(checkFile(file("README", ""))).toBe("README has no file type (like .pdf or .jpg).");
    expect(checkFile(file(".pdf", ""))).toBe(".pdf has no file type (like .pdf or .jpg).");
    expect(checkFile(file("empty.pdf", "application/pdf", 0))).toBe("empty.pdf is empty.");
    const long = `${"a".repeat(252)}.pdf`;
    expect(checkFile(file(long))).toBe(
      `${"a".repeat(77)}...: the name is longer than 255 characters.`,
    );
    expect(checkFile(file(`${"a".repeat(251)}.pdf`))).toBeNull();
  });

  it("reads the extension like the server", () => {
    expect(extensionOf("a.B.PdF")).toBe("pdf");
    expect(extensionOf("noext")).toBeUndefined();
    expect(extensionOf("trailing.")).toBeUndefined();
  });

  it("the picker offers every allowed extension and nothing executable", () => {
    expect(ACCEPT_ATTRIBUTE.split(",")).toEqual(
      expect.arrayContaining([".pdf", ".heic", ".jpg", ".docx", ".csv", ".txt", ".dwg", ".zip"]),
    );
    expect(ACCEPT_ATTRIBUTE).not.toMatch(/\.(exe|svg|html|js)\b/);
  });
});
