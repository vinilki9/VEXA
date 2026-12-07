import { useRef, type TouchEvent } from "react";

// Only a single downward gesture at the top of a non-interactive list.
export function isRefreshGesture(dx: number, dy: number, elapsed: number): boolean {
  return elapsed >= 0 && elapsed <= 1500 && dy >= 75 && dy > Math.abs(dx) * 1.5;
}
const excluded = '.maparea, .maplibregl-map, canvas, [data-no-refresh], input, textarea, select, button, a, [contenteditable], [role="dialog"], dialog';
function isAtTop(target: Element, root: Element): boolean {
  if ((document.scrollingElement?.scrollTop ?? window.scrollY) > 2) return false;
  for (let node: Element | null = target; node; node = node.parentElement) {
    if (node.scrollTop > 2) return false;
    if (node === root) return true;
  }
  return false;
}
export function useListRefresh(refresh: () => void, disabled = false) {
  const start = useRef<{x: number; y: number; id: number; at: number} | null>(null);
  const cancel = () => { start.current = null; };
  return {
    onTouchStart(event: TouchEvent<HTMLElement>) {
      cancel();
      const target = event.target;
      if (disabled || event.touches.length !== 1 || !(target instanceof Element) ||
          target.closest(excluded) || !isAtTop(target, event.currentTarget)) return;
      const touch = event.touches[0];
      start.current = {x: touch.clientX, y: touch.clientY, id: touch.identifier, at: Date.now()};
    },
    onTouchMove(event: TouchEvent<HTMLElement>) {
      if (event.touches.length !== 1) cancel();
      const target = event.target;
      if (!(target instanceof Element) || target.closest(excluded)) cancel();
    },
    onTouchCancel: cancel,
    onTouchEnd(event: TouchEvent<HTMLElement>) {
      const origin = start.current; cancel();
      if (!origin || disabled || event.touches.length !== 0 || event.changedTouches.length !== 1) return;
      const touch = event.changedTouches[0];
      if (touch.identifier === origin.id && isRefreshGesture(touch.clientX - origin.x, touch.clientY - origin.y, Date.now() - origin.at)) refresh();
    },
  };
}
