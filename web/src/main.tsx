import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Account } from "./Account";
import "./index.css";
import { ProductList } from "./ProductList";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <Account />
      <ProductList />
    </QueryClientProvider>
  </StrictMode>,
);
