import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import axios from 'axios';
import { toast } from 'sonner';

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
const inputCls =
  'w-full h-12 bg-black border-2 border-[#262626] rounded-none px-3 text-white placeholder:text-white/30 outline-none focus:border-[#fcee0a]';

const ResetPassword = () => {
  const [searchParams] = useSearchParams();
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const token = searchParams.get('token');

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (password !== confirmPassword) {
      toast.error('Passwords do not match.');
      return;
    }

    setLoading(true);
    try {
      await axios.post(`${API}/auth/reset-password`, { token, password });
      toast.success('Password reset successfully. Please sign in.');
      navigate('/login');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Could not reset your password.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 pt-24 pb-12" data-testid="reset-password-page">
      <div className="cut w-full max-w-md bg-[#0d0d0d] border-l-[3px] border-[#fcee0a] p-6 sm:p-8">
        <p className="font-mono text-sm text-[#00f0ff] mb-2">Account recovery</p>
        <h1 className="text-4xl font-bold uppercase text-white mb-4">
          Reset <span className="text-[#fcee0a]">Password</span>
        </h1>

        {!token ? (
          <div>
            <p className="text-sm text-white/60 mb-6">This reset link is incomplete or invalid.</p>
            <Link to="/forgot-password" className="cp-btn block w-full text-center !py-4">
              Request a new link
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="reset-password" className="block mb-2 text-sm uppercase tracking-wider text-white/70">
                New password
              </label>
              <input
                id="reset-password"
                type="password"
                autoComplete="new-password"
                minLength={6}
                maxLength={72}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                className={inputCls}
              />
            </div>
            <div>
              <label htmlFor="reset-confirm-password" className="block mb-2 text-sm uppercase tracking-wider text-white/70">
                Confirm new password
              </label>
              <input
                id="reset-confirm-password"
                type="password"
                autoComplete="new-password"
                minLength={6}
                maxLength={72}
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                required
                className={inputCls}
              />
            </div>
            <button type="submit" className="cp-btn w-full !py-4" disabled={loading}>
              {loading ? 'Updating...' : 'Reset password'}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-sm text-white/60">
          <Link to="/login" className="text-[#00f0ff] underline underline-offset-4">
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
};

export default ResetPassword;
