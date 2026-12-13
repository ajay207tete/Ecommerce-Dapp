import React, { createContext, useState, useContext, useEffect } from 'react';
import { useTonAddress, useTonConnectUI, useTonWallet } from '@tonconnect/ui-react';
import axios from 'axios';
import { toast } from 'sonner';

const AuthContext = createContext();

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(localStorage.getItem('token'));
  const [loading, setLoading] = useState(true);
  const [walletProofChallenge, setWalletProofChallenge] = useState(null);
  const walletAddress = useTonAddress();
  const wallet = useTonWallet();
  const [tonConnectUI] = useTonConnectUI();

  useEffect(() => {
    if (token) {
      fetchUser();
    } else {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    // Monitor wallet connection status
    const handleStatusChange = (walletInfo) => {
      if (walletInfo) {
        console.log('Wallet connected:', walletInfo);
        toast.success('Wallet connected successfully!');
      }
    };

    // Listen for connection changes
    if (tonConnectUI) {
      tonConnectUI.onStatusChange(handleStatusChange);
    }

    return () => {
      if (tonConnectUI) {
        tonConnectUI.onStatusChange(() => {});
      }
    };
  }, [tonConnectUI]);

  useEffect(() => {
    if (!user || !token) return undefined;
    if (user.wallet_verified && user.wallet_address === walletAddress) return undefined;
    let active = true;
    tonConnectUI?.setConnectRequestParameters({ state: 'loading' });
    axios.post(
      `${API}/nft/wallet-proof-challenge`,
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    ).then(response => {
      if (active && tonConnectUI) {
        setWalletProofChallenge(response.data.payload);
        tonConnectUI.setConnectRequestParameters({
          state: 'ready',
          value: { tonProof: response.data.payload }
        });
      }
    }).catch(error => {
      console.error('Unable to prepare TON wallet verification:', error);
    });
    return () => { active = false; };
  }, [user?.id, user?.wallet_verified, user?.wallet_address, token, tonConnectUI]);

  useEffect(() => {
    // Update user wallet address when wallet connects
    if (walletAddress && user && (!user.wallet_verified || user.wallet_address !== walletAddress)) {
      updateUserWallet(walletAddress);
    }
  }, [walletAddress, user?.id, user?.wallet_verified, user?.wallet_address, wallet, token, walletProofChallenge]);

  const fetchUser = async () => {
    try {
      const response = await axios.get(`${API}/auth/me`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setUser(response.data);
    } catch (error) {
      console.error('Failed to fetch user:', error);
      logout();
    } finally {
      setLoading(false);
    }
  };

  const updateUserWallet = async (address) => {
    try {
      const tonProof = wallet?.connectItems?.tonProof;
      const signedProof = tonProof?.proof;
      if (!signedProof?.signature || !wallet?.account?.publicKey
          || signedProof.payload !== walletProofChallenge) {
        toast.error('Reconnect your wallet to approve Thruster wallet verification.');
        return;
      }
      await axios.post(
        `${API}/nft/verify-wallet`,
        {
          wallet_address: address,
          proof: {
            ...signedProof,
            public_key: wallet.account.publicKey
          }
        },
        { headers: { Authorization: `Bearer ${token}` } }
      );
      setUser(prev => ({ ...prev, wallet_address: address, wallet_verified: true }));
      try {
        await axios.post(
          `${API}/nft/mint-genesis`,
          {},
          { headers: { Authorization: `Bearer ${token}` } }
        );
      } catch (error) {
        console.error('Genesis mint could not be submitted:', error.response?.data || error);
      }
      toast.success('Wallet linked to your account!');
    } catch (error) {
      console.error('Failed to update wallet:', error);
      toast.error(error.response?.data?.detail || 'Wallet verification failed.');
    }
  };

  const login = async (email, password) => {
    try {
      const response = await axios.post(`${API}/auth/login`, { email, password });
      setToken(response.data.token);
      setUser(response.data.user);
      setLoading(false);
      localStorage.setItem('token', response.data.token);
      return { success: true };
    } catch (error) {
      return { success: false, error: error.response?.data?.detail || 'Login failed' };
    }
  };

  const register = async (email, password, wallet_address) => {
    try {
      const response = await axios.post(`${API}/auth/register`, {
        email,
        password,
        wallet_address: wallet_address || walletAddress
      });
      setToken(response.data.token);
      setUser(response.data.user);
      setLoading(false);
      localStorage.setItem('token', response.data.token);
      return { success: true };
    } catch (error) {
      return { success: false, error: error.response?.data?.detail || 'Registration failed' };
    }
  };

  const googleLogin = async (credential) => {
    try {
      const response = await axios.post(`${API}/auth/google`, { credential });
      setToken(response.data.token);
      setUser(response.data.user);
      setLoading(false);
      localStorage.setItem('token', response.data.token);
      return { success: true };
    } catch (error) {
      return {
        success: false,
        error: error.response?.data?.detail || 'Google sign-in failed'
      };
    }
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    localStorage.removeItem('token');
    if (tonConnectUI && tonConnectUI.connected) {
      tonConnectUI.disconnect();
    }
  };

  return (
    <AuthContext.Provider value={{ user, token, login, register, googleLogin, logout, loading, walletAddress, wallet, tonConnectUI }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return context;
};