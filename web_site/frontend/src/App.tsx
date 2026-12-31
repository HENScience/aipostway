import { useEffect } from 'react';
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom';
import { Nav } from './components/Nav';
import { Footer } from './components/Footer';
import { trackPageView } from './api';
import { Contact } from './pages/Contact';
import { DataAgent } from './pages/DataAgent';
import { Gateway } from './pages/Gateway';
import { GeneralAgent } from './pages/GeneralAgent';
import { Home } from './pages/Home';
import { NotFound } from './pages/NotFound';
import { Pricing } from './pages/Pricing';

function RouteEffects() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
    trackPageView(pathname);
  }, [pathname]);
  return null;
}

function AppShell() {
  const location = useLocation();
  return (
    <>
      <div className="site-bg" aria-hidden="true">
        <div className="site-bg-grid" />
        <div className="site-bg-glow glow-a" />
        <div className="site-bg-glow glow-b" />
        <div className="site-bg-noise" />
      </div>
      <RouteEffects />
      <Nav />
      <main className="site-main" key={location.pathname}>
        <Routes location={location}>
          <Route path="/" element={<Home />} />
          <Route path="/product/dataagent" element={<DataAgent />} />
          <Route path="/product/agent" element={<GeneralAgent />} />
          <Route path="/product/gateway" element={<Gateway />} />
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/contact" element={<Contact />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <Footer />
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}
