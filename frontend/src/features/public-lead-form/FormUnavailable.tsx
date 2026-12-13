/** The same neutral result for unknown and disabled forms (S1-006 AC6): nothing about whether the
 * organization exists. */
export function FormUnavailable() {
  return (
    <section className="flex flex-col gap-2 py-8 text-center">
      <h1 className="text-xl font-semibold">This form isn&apos;t available.</h1>
      <p className="text-muted-foreground">
        Check the link you followed, or contact the company directly.
      </p>
    </section>
  );
}
