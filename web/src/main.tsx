import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router";
import { Account } from "./Account";
import "./index.css";
import { ProductDetail } from "./ProductDetail";
import { ProductList } from "./ProductList";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <Account />
      <BrowserRouter>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
          <Route path="*" element={<ProductList />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
