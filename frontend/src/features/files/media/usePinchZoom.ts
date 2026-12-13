import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";

export const MIN_SCALE = 1;
export const MAX_SCALE = 5;
/** A horizontal drag at least this long (px) and mostly sideways is a swipe. */
export const SWIPE_DISTANCE = 60;

type Point = { x: number; y: number };
export type Transform = { scale: number; x: number; y: number };
export type SwipeDirection = "left" | "right";

const IDENTITY: Transform = { scale: 1, x: 0, y: 0 };

export function clampScale(scale: number): number {
  if (!Number.isFinite(scale)) return MIN_SCALE;
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale));
}

export function distance(a: Point, b: Point): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

/** "left" when the finger moved left (show the next one), null for a tap or a vertical drag. */
export function swipeOf(dx: number, dy: number): SwipeDirection | null {
  if (Math.abs(dx) < SWIPE_DISTANCE || Math.abs(dx) < Math.abs(dy) * 1.5) return null;
  return dx < 0 ? "left" : "right";
}

type Options = { onSwipe?: (direction: SwipeDirection) => void };

type Gesture = {
  startDistance: number;
  startScale: number;
  start: Point;
  last: Point;
};

/**
 * Pinch-zoom, pan and swipe with Pointer Events (S1-013 AC10), no library. Spread `bind` on the
 * element and give that element `touch-action: none`. Two fingers zoom (1x to 5x); one finger
 * pans while zoomed in, and at 1x a sideways swipe calls `onSwipe`. `zoomBy` serves the buttons.
 */
export function usePinchZoom({ onSwipe }: Options = {}) {
  const [transform, setTransformState] = useState<Transform>(IDENTITY);
  const current = useRef<Transform>(IDENTITY);
  const pointers = useRef(new Map<number, Point>());
  const gesture = useRef<Gesture | null>(null);
  const onSwipeRef = useRef(onSwipe);
  useEffect(() => {
    onSwipeRef.current = onSwipe;
  });

  const apply = useCallback((next: Transform) => {
    current.current = next;
    setTransformState(next);
  }, []);

  const reset = useCallback(() => {
    pointers.current.clear();
    gesture.current = null;
    apply(IDENTITY);
  }, [apply]);

  const zoomBy = useCallback(
    (factor: number) => {
      const scale = clampScale(current.current.scale * factor);
      apply(scale === MIN_SCALE ? IDENTITY : { ...current.current, scale });
    },
    [apply],
  );

  const onPointerDown = useCallback((event: ReactPointerEvent<HTMLElement>) => {
    const point = { x: event.clientX, y: event.clientY };
    pointers.current.set(event.pointerId, point);
    event.currentTarget.setPointerCapture(event.pointerId);
    const [a, b] = [...pointers.current.values()];
    gesture.current = {
      startDistance: a && b ? distance(a, b) : 0,
      startScale: current.current.scale,
      start: point,
      last: point,
    };
  }, []);

  const onPointerMove = useCallback(
    (event: ReactPointerEvent<HTMLElement>) => {
      if (!pointers.current.has(event.pointerId)) return;
      const point = { x: event.clientX, y: event.clientY };
      pointers.current.set(event.pointerId, point);
      const state = gesture.current;
      if (!state) return;
      const [a, b] = [...pointers.current.values()];
      if (a && b && state.startDistance > 0) {
        const scale = clampScale((state.startScale * distance(a, b)) / state.startDistance);
        apply(scale === MIN_SCALE ? IDENTITY : { ...current.current, scale });
        return;
      }
      const dx = point.x - state.last.x;
      const dy = point.y - state.last.y;
      state.last = point;
      if (current.current.scale > MIN_SCALE) {
        apply({ ...current.current, x: current.current.x + dx, y: current.current.y + dy });
      }
    },
    [apply],
  );

  const end = useCallback((event: ReactPointerEvent<HTMLElement>, cancelled: boolean) => {
    const known = pointers.current.has(event.pointerId);
    pointers.current.delete(event.pointerId);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    const state = gesture.current;
    if (pointers.current.size > 0) {
      // A finger lifted during a pinch: what is left is no swipe.
      if (state) state.startDistance = 0;
      return;
    }
    gesture.current = null;
    if (!known || !state || cancelled) return;
    const direction = swipeOf(event.clientX - state.start.x, event.clientY - state.start.y);
    if (direction && state.startScale === MIN_SCALE && current.current.scale === MIN_SCALE) {
      onSwipeRef.current?.(direction);
    }
  }, []);

  const bind = {
    onPointerDown,
    onPointerMove,
    onPointerUp: (event: ReactPointerEvent<HTMLElement>) => {
      end(event, false);
    },
    onPointerCancel: (event: ReactPointerEvent<HTMLElement>) => {
      end(event, true);
    },
  };

  return { transform, bind, reset, zoomBy };
}
