import React, { createContext, useState, useContext, useEffect } from 'react';
import axios from 'axios';
import { toast } from 'sonner';
import { useAuth } from './AuthContext';

const CartContext = createContext();

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
const GUEST_CART_ID_KEY = 'guestCartId';

const readGuestCart = () => {
  const savedCart = localStorage.getItem('cart');
  if (!savedCart) return [];

  try {
    const parsedCart = JSON.parse(savedCart);
    return Array.isArray(parsedCart) ? parsedCart : [];
  } catch (error) {
    console.error('Failed to read guest cart:', error);
    localStorage.removeItem('cart');
    return [];
  }
};

const getGuestCartId = () => {
  let guestCartId = localStorage.getItem(GUEST_CART_ID_KEY);
  if (!guestCartId) {
    guestCartId = window.crypto?.randomUUID
      ? window.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    localStorage.setItem(GUEST_CART_ID_KEY, guestCartId);
  }
  return guestCartId;
};

const isSameCartItem = (left, right) => (
  left.item_id === right.item_id
  && left.item_type === right.item_type
  && left.size === right.size
  && left.color === right.color
);

const addItem = (items, newItem) => {
  const existing = items.find(item => isSameCartItem(item, newItem));
  if (existing) {
    return items.map(item => (
      isSameCartItem(item, newItem)
        ? { ...item, quantity: item.quantity + newItem.quantity }
        : item
    ));
  }
  return [...items, newItem];
};

export const CartProvider = ({ children }) => {
  const [cartItems, setCartItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const { token, user, loading: authLoading } = useAuth();

  useEffect(() => {
    if (authLoading) {
      setLoading(true);
      return undefined;
    }

    let active = true;
    const loadCart = async () => {
      if (!token || !user) {
        setCartItems(readGuestCart());
        setLoading(false);
        return;
      }

      setLoading(true);
      const headers = { Authorization: `Bearer ${token}` };
      try {
        const guestItems = readGuestCart();
        if (guestItems.length > 0) {
          await axios.post(
            `${API}/cart/merge`,
            { guest_cart_id: getGuestCartId(), items: guestItems },
            { headers }
          );
          localStorage.removeItem('cart');
          localStorage.removeItem(GUEST_CART_ID_KEY);
        }

        const response = await axios.get(`${API}/cart`, { headers });
        if (active) setCartItems(response.data.items || []);
      } catch (error) {
        console.error('Failed to load account cart:', error);
        toast.error('Could not sync your cart. Please try again.');
        try {
          const response = await axios.get(`${API}/cart`, { headers });
          if (active) setCartItems(response.data.items || []);
        } catch (fetchError) {
          console.error('Failed to fetch account cart:', fetchError);
          if (active) setCartItems([]);
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    loadCart();
    return () => { active = false; };
  }, [authLoading, token, user?.id]);

  const addToCart = async (item) => {
    if (token) {
      try {
        const response = await axios.post(`${API}/cart`, item, {
          headers: { Authorization: `Bearer ${token}` }
        });
        setCartItems(response.data.items || []);
        return true;
      } catch (error) {
        console.error('Failed to add to account cart:', error);
        toast.error('Could not add this item to your account cart.');
        return false;
      }
    }

    const nextItems = addItem(cartItems, item);
    setCartItems(nextItems);
    localStorage.setItem('cart', JSON.stringify(nextItems));
    getGuestCartId();
    return true;
  };

  const removeFromCart = async (itemId) => {
    if (token) {
      try {
        const response = await axios.delete(`${API}/cart/${itemId}`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        setCartItems(response.data.items || []);
        return true;
      } catch (error) {
        console.error('Failed to remove account cart item:', error);
        toast.error('Could not remove this item from your cart.');
        return false;
      }
    }

    const nextItems = cartItems.filter(item => item.item_id !== itemId);
    setCartItems(nextItems);
    localStorage.setItem('cart', JSON.stringify(nextItems));
    if (nextItems.length === 0) localStorage.removeItem(GUEST_CART_ID_KEY);
    return true;
  };

  const updateQuantity = async (itemId, quantity) => {
    if (quantity <= 0) return removeFromCart(itemId);

    if (token) {
      try {
        const response = await axios.patch(
          `${API}/cart/${itemId}/quantity`,
          { quantity },
          { headers: { Authorization: `Bearer ${token}` } }
        );
        setCartItems(response.data.items || []);
        return true;
      } catch (error) {
        console.error('Failed to update account cart quantity:', error);
        toast.error('Could not update the item quantity.');
        return false;
      }
    }

    const nextItems = cartItems.map(item => (
      item.item_id === itemId ? { ...item, quantity } : item
    ));
    setCartItems(nextItems);
    localStorage.setItem('cart', JSON.stringify(nextItems));
    return true;
  };

  const clearCart = async () => {
    if (token) {
      try {
        await axios.delete(`${API}/cart`, {
          headers: { Authorization: `Bearer ${token}` }
        });
      } catch (error) {
        console.error('Failed to clear account cart:', error);
        toast.error('Could not clear your cart.');
        return false;
      }
    }

    setCartItems([]);
    localStorage.removeItem('cart');
    localStorage.removeItem(GUEST_CART_ID_KEY);
    return true;
  };

  const total = cartItems.reduce((sum, item) => sum + item.price * item.quantity, 0);

  return (
    <CartContext.Provider
      value={{
        cartItems,
        addToCart,
        removeFromCart,
        updateQuantity,
        clearCart,
        total,
        loading
      }}
    >
      {children}
    </CartContext.Provider>
  );
};

export const useCart = () => {
  const context = useContext(CartContext);
  if (!context) {
    throw new Error('useCart must be used within CartProvider');
  }
  return context;
};
