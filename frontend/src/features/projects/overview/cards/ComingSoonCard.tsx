import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/** The shared shell of a placeholder slot: a title and "Available soon", never a number. */
export function ComingSoonCard({ title, hint }: { title: string; hint: string }) {
  return (
    <Card aria-label={title} className="border-dashed">
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-1">
        <p className="text-sm font-medium text-muted-foreground">Available soon</p>
        <p className="text-sm text-muted-foreground">{hint}</p>
      </CardContent>
    </Card>
  );
}
