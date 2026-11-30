import { loginErrorMessage } from './loginError';

describe('loginErrorMessage', () => {
  const err = (status?: number) => (status ? { response: { status } } : new Error('Network Error'));

  it('blames the password only for 401', () => {
    expect(loginErrorMessage(err(401))).toMatch(/Invalid email or password/);
  });
  it('explains an unreachable server instead of a wrong password', () => {
    for (const e of [err(), err(502), err(503), err(504)]) {
      expect(loginErrorMessage(e)).toMatch(/Cannot reach the ClassroomGuard server/);
      expect(loginErrorMessage(e)).not.toMatch(/password/);
    }
  });
  it('covers disabled accounts, rate limits and server errors', () => {
    expect(loginErrorMessage(err(403))).toMatch(/disabled/);
    expect(loginErrorMessage(err(429))).toMatch(/Too many/);
    expect(loginErrorMessage(err(500))).toMatch(/error 500/);
  });
});
