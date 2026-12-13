import { fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { clampScale, distance, swipeOf, usePinchZoom } from "./usePinchZoom";

function Pad({ onSwipe }: { onSwipe: (direction: "left" | "right") => void }) {
  const { transform, bind, zoomBy, reset } = usePinchZoom({ onSwipe });
  return (
    <div>
      <div data-testid="pad" {...bind} />
      <output data-testid="transform">
        {`${String(transform.scale)}|${String(transform.x)}|${String(transform.y)}`}
      </output>
      <button
        type="button"
        onClick={() => {
          zoomBy(2);
        }}
      >
        in
      </button>
      <button type="button" onClick={reset}>
        reset
      </button>
    </div>
  );
}

beforeEach(() => {
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
  Element.prototype.hasPointerCapture = vi.fn(() => false);
});

const down = (id: number, x: number, y: number) => {
  fireEvent.pointerDown(screen.getByTestId("pad"), { pointerId: id, clientX: x, clientY: y });
};
const move = (id: number, x: number, y: number) => {
  fireEvent.pointerMove(screen.getByTestId("pad"), { pointerId: id, clientX: x, clientY: y });
};
const up = (id: number, x: number, y: number) => {
  fireEvent.pointerUp(screen.getByTestId("pad"), { pointerId: id, clientX: x, clientY: y });
};
const state = () => screen.getByTestId("transform").textContent;

describe("pinch-zoom helpers", () => {
  it("clamps the scale to 1x..5x", () => {
    expect(clampScale(0.2)).toBe(1);
    expect(clampScale(2.5)).toBe(2.5);
    expect(clampScale(50)).toBe(5);
    expect(clampScale(Number.NaN)).toBe(1);
  });

  it("measures the distance between two fingers", () => {
    expect(distance({ x: 0, y: 0 }, { x: 3, y: 4 })).toBe(5);
  });

  it("calls only long, mostly sideways drags a swipe", () => {
    expect(swipeOf(-120, 10)).toBe("left");
    expect(swipeOf(120, -10)).toBe("right");
    expect(swipeOf(-30, 0)).toBeNull(); // too short
    expect(swipeOf(-100, 90)).toBeNull(); // mostly vertical
    expect(swipeOf(0, 0)).toBeNull(); // a tap
  });
});

describe("usePinchZoom (S1-013 AC10)", () => {
  it("a sideways swipe at 1x calls onSwipe; a tap does not", () => {
    const onSwipe = vi.fn();
    render(<Pad onSwipe={onSwipe} />);
    down(1, 250, 100);
    up(1, 252, 101);
    expect(onSwipe).not.toHaveBeenCalled();
    down(1, 250, 100);
    move(1, 200, 100);
    up(1, 120, 104);
    expect(onSwipe).toHaveBeenCalledWith("left");
    down(1, 100, 100);
    up(1, 240, 90);
    expect(onSwipe).toHaveBeenLastCalledWith("right");
    expect(onSwipe).toHaveBeenCalledTimes(2);
  });

  it("two fingers moving apart zoom in, and moving together zoom back out to 1x", () => {
    render(<Pad onSwipe={vi.fn()} />);
    down(1, 100, 100);
    down(2, 200, 100);
    move(2, 300, 100); // distance 100 -> 200
    expect(state()).toBe("2|0|0");
    move(2, 600, 100); // 5x cap
    expect(state()).toBe("5|0|0");
    move(2, 150, 100); // 100 -> 50
    expect(state()).toBe("1|0|0");
  });

  it("one finger pans while zoomed in, and a swipe then does not page", () => {
    const onSwipe = vi.fn();
    render(<Pad onSwipe={onSwipe} />);
    fireEvent.click(screen.getByRole("button", { name: "in" }));
    expect(state()).toBe("2|0|0");
    down(1, 200, 200);
    move(1, 150, 220);
    move(1, 100, 240);
    up(1, 100, 240);
    expect(state()).toBe("2|-100|40");
    expect(onSwipe).not.toHaveBeenCalled();
  });

  it("zoomBy never goes past the limits and reset returns to 1x", () => {
    render(<Pad onSwipe={vi.fn()} />);
    for (let i = 0; i < 5; i += 1) fireEvent.click(screen.getByRole("button", { name: "in" }));
    expect(state()).toBe("5|0|0");
    fireEvent.click(screen.getByRole("button", { name: "reset" }));
    expect(state()).toBe("1|0|0");
  });

  it("a cancelled gesture is no swipe", () => {
    const onSwipe = vi.fn();
    render(<Pad onSwipe={onSwipe} />);
    down(1, 250, 100);
    fireEvent.pointerCancel(screen.getByTestId("pad"), {
      pointerId: 1,
      clientX: 100,
      clientY: 100,
    });
    expect(onSwipe).not.toHaveBeenCalled();
  });
});
