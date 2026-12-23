// From react-router/dom: the same provider, with ReactDOM.flushSync wired in (useOpenCase needs it).
import { RouterProvider } from "react-router/dom";
import { Providers } from "./providers";
import { router } from "./router";

export function App() {
  return (
    <Providers>
      <RouterProvider router={router} />
    </Providers>
  );
}
