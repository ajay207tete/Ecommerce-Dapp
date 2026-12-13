import { SpeedInsights } from '@vercel/speed-insights/react';
import { Analytics } from '@vercel/analytics/react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { TonConnectUIProvider, THEME } from '@tonconnect/ui-react';
import { AuthProvider } from './contexts/AuthContext';
import { CartProvider } from './contexts/CartContext';
import { Toaster } from './components/ui/sonner';
import Navbar from './components/Navbar';
import IntroAnimation from './components/IntroAnimation';
import Assistant from './components/Assistant';
import Home from './pages/Home';
import Products from './pages/Products';
import ProductDetail from './pages/ProductDetail';
import Services from './pages/Services';
import HotelDetail from './pages/HotelDetail';
import Cart from './pages/Cart';
import Checkout from './pages/Checkout';
import Dashboard from './pages/Dashboard';
import RewardCenter from './pages/RewardCenter';
import NFTGallery from './pages/NFTGallery';
import Defi from './pages/Defi';
import AdminPanel from './pages/AdminPanel';
import Login from './pages/Login';
import Register from './pages/Register';
import ForgotPassword from './pages/ForgotPassword';
import ResetPassword from './pages/ResetPassword';
import About from './pages/About';
import PaymentSuccess from './pages/PaymentSuccess';
import './App.css';

// Use environment variable or deployed URL for manifest
const manifestUrl = process.env.REACT_APP_TON_MANIFEST_URL || 'https://ecommerce-dapp-i9u9.vercel.app/tonconnect-manifest.json';

function App() {
  return (
    <TonConnectUIProvider 
      manifestUrl={manifestUrl}
      uiPreferences={{
        theme: THEME.DARK,
        borderRadius: 'none',
        colorsSet: {
          [THEME.DARK]: {
            connectButton: { background: '#fcee0a', foreground: '#000000' },
            accent: '#fcee0a'
          }
        }
      }}
      walletsListConfiguration={{
        includeWallets: [
          {
            appName: "tonkeeper",
            name: "Tonkeeper",
            imageUrl: "https://tonkeeper.com/assets/tonconnect-icon.png",
            aboutUrl: "https://tonkeeper.com",
            universalLink: "https://app.tonkeeper.com/ton-connect",
            bridgeUrl: "https://bridge.tonapi.io/bridge",
            platforms: ["ios", "android", "chrome", "firefox"]
          },
          {
            appName: "mytonwallet",
            name: "MyTonWallet",
            imageUrl: "https://static.mytonwallet.io/icon-256.png",
            aboutUrl: "https://mytonwallet.io",
            universalLink: "https://connect.mytonwallet.org",
            platforms: ["chrome", "firefox", "safari"]
          }
        ]
      }}
      actionsConfiguration={{
        twaReturnUrl: 'https://t.me/ThrusterBot'
      }}
    >
      <AuthProvider>
        <CartProvider>
          <BrowserRouter>
            {/* Intro animation: logo, atom, wormhole, blockchain tunnel */}
            <IntroAnimation />

            {/* Vercel analytics (visitor counts and page speed) */}
            <Analytics />
            <SpeedInsights />

            {/* Site assistant (chat bubble, bottom right) */}
            <Assistant />

            <div className="w-full overflow-x-hidden text-foreground">
              <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
                <Navbar />
                <Routes>
                  <Route path="/" element={<Home />} />
                  <Route path="/products" element={<Products />} />
                  <Route path="/products/:id" element={<ProductDetail />} />
                  <Route path="/services" element={<Services />} />
                  <Route path="/hotels/:id" element={<HotelDetail />} />
                  <Route path="/cart" element={<Cart />} />
                  <Route path="/checkout" element={<Checkout />} />
                  <Route path="/dashboard" element={<Dashboard />} />
                  <Route path="/rewards" element={<RewardCenter />} />
                  <Route path="/nfts" element={<NFTGallery />} />
                  <Route path="/defi" element={<Defi />} />
                  <Route path="/admin" element={<AdminPanel />} />
                  <Route path="/login" element={<Login />} />
                  <Route path="/register" element={<Register />} />
                  <Route path="/forgot-password" element={<ForgotPassword />} />
                  <Route path="/reset-password" element={<ResetPassword />} />
                  <Route path="/about" element={<About />} />
                  <Route path="/payment-success" element={<PaymentSuccess />} />
                </Routes>
                <Toaster position="top-right" />
              </div>
            </div>
          </BrowserRouter>
        </CartProvider>
      </AuthProvider>
    </TonConnectUIProvider>
  );
}

export default App;