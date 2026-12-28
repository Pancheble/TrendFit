import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router";
import { Cart } from "./Cart";
import { Login } from "./Account";
import { Categories } from "./Categories";
import { Chat } from "./Chat";
import { Checkout, CheckoutDone, CheckoutFail } from "./Checkout";
import { Cosmetics } from "./Cosmetics";
import { MakeOutfit } from "./Compose";
import { Home } from "./Home";
import "./index.css";
import { Layout } from "./Layout";
import { Orders } from "./Orders";
import { OutfitDetail, OutfitList } from "./Outfits";
import { ProductDetail } from "./ProductDetail";
import { ProductList } from "./ProductList";
import { Profile } from "./Profile";
import { Ranking } from "./Ranking";
import { Search } from "./Search";
import { Sources } from "./Sources";
import { TalkOutfit } from "./Talk";
import { Trends } from "./Trends";
import { TryOn } from "./TryOn";
import { Wishlist } from "./Wishlist";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<Home />} />
            <Route path="/login" element={<Login />} />
            <Route path="/products" element={<ProductList />} />
            <Route path="/search" element={<Search />} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/ranking" element={<Ranking />} />
            <Route path="/trends" element={<Trends />} />
            <Route path="/products/:id" element={<ProductDetail />} />
            <Route path="/new" element={<ProductList key="new" page="new" />} />
            <Route
              path="/sale"
              element={<ProductList key="sale" page="sale" />}
            />
            <Route path="/brands/:brand" element={<ProductList />} />
            <Route path="/outfits" element={<OutfitList />} />
            <Route path="/outfits/make" element={<MakeOutfit />} />
            <Route path="/outfits/:id" element={<OutfitDetail />} />
            <Route path="/outfits/:id/talk" element={<TalkOutfit />} />
            <Route path="/tryon/:id" element={<TryOn />} />
            <Route path="/categories" element={<Categories />} />
            <Route path="/sources" element={<Sources />} />
            <Route path="/cosmetics" element={<Cosmetics />} />
            <Route path="/wishlist" element={<Wishlist />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="/cart" element={<Cart />} />
            <Route path="/checkout" element={<Checkout />} />
            <Route path="/checkout/done" element={<CheckoutDone />} />
            <Route path="/checkout/fail/:id" element={<CheckoutFail />} />
            <Route path="/orders" element={<Orders />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
