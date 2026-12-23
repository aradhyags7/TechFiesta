/** If the 3D view throws while drawing, the parent goes back to 2D instead of losing the panel. */
import { Component, type ReactNode } from "react";

export class Ring3DBoundary extends Component<{ onFail: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.warn("3D ring view failed, back to 2D:", error);
    this.props.onFail();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}
