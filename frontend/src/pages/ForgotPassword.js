import { useState } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { toast } from 'sonner';

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
const inputCls =
  'w-full h-12 bg-black border-2 border-[#262626] rounded-none px-3 text-white placeholder:text-white/30 outline-none focus:border-[#fcee0a]';

const ForgotPassword = () => {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setLoading(true);
    try {
      const response = await axios.post(`${API}/auth/forgot-password`, { email });
      setSubmitted(true);
      toast.success(response.data.message);
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not request a password reset.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-24 pb-12" data-testid="forgot-password-page">
      <div className="cut w-full max-w-md bg-[#0d0d0d] border-l-[3px] border-[#fcee0a] p-6 sm:p-8">
        <p className="font-mono text-sm text-[#00f0ff] mb-2">Account recovery</p>
        <h1 className="text-4xl font-bold uppercase text-white mb-4">
          Forgot <span className="text-[#fcee0a]">Password?</span>
        </h1>
        <p className="text-sm text-white/60 mb-6">
          Enter your account email. If it is registered, we will send a one-time reset link.
        </p>

        {submitted ? (
          <p className="border border-[#262626] p-4 text-sm text-white/80" role="status">
            If an account exists for that email, a password reset link will be sent.
          </p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <label htmlFor="forgot-email" className="block text-sm uppercase tracking-wider text-white/70">
              Email
            </label>
            <input
              id="forgot-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              className={inputCls}
            />
            <button type="submit" className="cp-btn w-full !py-4" disabled={loading}>
              {loading ? 'Sending...' : 'Send reset link'}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-sm text-white/60">
          Remembered it?{' '}
          <Link to="/login" className="text-[#00f0ff] underline underline-offset-4">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
};

export default ForgotPassword;
