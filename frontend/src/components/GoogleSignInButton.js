import { GoogleLogin, GoogleOAuthProvider } from '@react-oauth/google';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { useAuth } from '../contexts/AuthContext';

const clientId = process.env.REACT_APP_GOOGLE_CLIENT_ID;

const GoogleSignInButton = () => {
  const { googleLogin } = useAuth();
  const navigate = useNavigate();

  if (!clientId) return null;

  const handleSuccess = async (credentialResponse) => {
    if (!credentialResponse.credential) {
      toast.error('Google did not return a sign-in credential.');
      return;
    }

    const result = await googleLogin(credentialResponse.credential);
    if (result.success) {
      toast.success('Signed in with Google.');
      navigate('/dashboard');
    } else {
      toast.error(result.error);
    }
  };

  return (
    <div className="mt-5 flex justify-center">
      <GoogleOAuthProvider clientId={clientId}>
        <GoogleLogin
          onSuccess={handleSuccess}
          onError={() => toast.error('Google sign-in failed. Please try again.')}
          theme="filled_black"
          shape="rectangular"
          text="continue_with"
        />
      </GoogleOAuthProvider>
    </div>
  );
};

export default GoogleSignInButton;
