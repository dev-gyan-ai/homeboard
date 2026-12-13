import { Component, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

type Boundary = { children: ReactNode; title: string };

/** Catches a render error inside one card so the rest of the home screen keeps working. */
class CardBoundary extends Component<Boundary, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (this.state.failed) {
      return (
        <p role="alert" className="text-sm">
          {`${this.props.title} can't be shown right now.`}
        </p>
      );
    }
    return this.props.children;
  }
}

type Props = {
  title: string;
  /** Test id suffix and anchor for the card. */
  name: string;
  isPending?: boolean;
  isError?: boolean;
  onRetry?: () => void;
  children?: ReactNode;
};

/** A dashboard card: title, loading skeleton, its own error state with Retry, then content. */
export function CardFrame({ title, name, isPending, isError, onRetry, children }: Props) {
  let body: ReactNode = children;
  if (isPending) {
    body = (
      <div role="status" aria-label={`Loading ${title}`} className="flex flex-col gap-2">
        <Skeleton className="h-6 w-1/2" />
        <Skeleton className="h-11 w-full" />
        <Skeleton className="h-11 w-full" />
      </div>
    );
  } else if (isError) {
    body = (
      <div role="alert" className="flex flex-col items-start gap-3">
        <p className="text-sm">{`Couldn't load ${title.toLowerCase()}.`}</p>
        <Button variant="outline" className="min-h-11" onClick={onRetry}>
          Retry
        </Button>
      </div>
    );
  }
  return (
    <Card data-testid={`card-${name}`} aria-labelledby={`card-${name}-title`}>
      <CardHeader>
        <CardTitle id={`card-${name}-title`}>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <CardBoundary title={title}>{body}</CardBoundary>
      </CardContent>
    </Card>
  );
}

/** Row and link style: 44 px touch targets (AC8). */
export const rowLinkClass =
  "flex min-h-11 min-w-0 items-center gap-2 rounded-md px-2 py-1 hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";
export const seeAllClass =
  "inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-4 hover:underline";
