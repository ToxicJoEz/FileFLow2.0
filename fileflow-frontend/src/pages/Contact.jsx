import React, { useState } from 'react';
import PageHead, { HeadFact } from '../components/PageHead';
import { MessagesSquare, Mail, Bug, Handshake, MailCheck } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useFormik } from 'formik';
import { z } from 'zod';
import { withZodSchema } from 'formik-validator-zod';
import { toast } from 'react-toastify';
import { submitContactForm } from '../services/form.service';
import CustomSelect from '../components/CustomSelect';
import Loader from '../components/Loader';

const contactSchema = z.object({
  firstName: z.string().min(1, "First name is required"),
  lastName: z.string().min(1, "Last name is required"),
  email: z.string().email("Please enter a valid email"),
  topic: z.string(),
  message: z.string().min(10, "Please provide more details in your message")
});

export default function Contact() {
  const [submitted, setSubmitted] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState('');

  const formik = useFormik({
    initialValues: {
      firstName: '',
      lastName: '',
      email: '',
      topic: 'General question',
      message: ''
    },
    validate: withZodSchema(contactSchema),
    onSubmit: async (values) => {
      setIsSubmitting(true);
      setFormError('');
      try {
        await submitContactForm(values);
        setSubmitted(true);
      } catch (error) {
        setFormError(error.response?.data?.message || "Failed to send message");
      } finally {
        setIsSubmitting(false);
      }
    },
  });

  return (
    <>
      <div className="container">
        <PageHead
          kicker="Contact"
          title="We're here to help."
          lead="A question, a bug report, or just saying hi? Pick the channel that suits you, or send us a message."
          aside={(
            <>
              <HeadFact value="< 2h" label="Forum replies, usually" />
              <HeadFact value="24h" label="Email replies" tone="gold" />
            </>
          )}
        />
      </div>
      
      <div className="container">
        <div className="contact-layout">
          <div className="anim-fade-up">
            <div className="section-label">Channels</div>
            <h2 className="section-title" style={{ fontSize: 'clamp(28px, 3vw, 40px)' }}>How to reach us</h2>
            <div className="contact-channels">
              <Link to="/community" className="channel-card">
                <div className="channel-icon"><MessagesSquare size={18} aria-hidden="true" /></div>
                <div>
                  <div className="channel-name">Community Forum</div>
                  <div className="channel-desc">Fastest answers. Other FileFlow users and our team reply here.</div>
                  <div className="channel-tag">Usually answered in &lt;2h</div>
                </div>
              </Link>
              <a href="mailto:support@file-flow.com" className="channel-card">
                <div className="channel-icon"><Mail size={18} aria-hidden="true" /></div>
                <div>
                  <div className="channel-name">Email support</div>
                  <div className="channel-desc">For billing issues, account problems, or anything that needs privacy.</div>
                  <div className="channel-tag">support@file-flow.com · Reply within 24h</div>
                </div>
              </a>
              <Link to="/community" className="channel-card">
                <div className="channel-icon"><Bug size={18} aria-hidden="true" /></div>
                <div>
                  <div className="channel-name">Bug reports</div>
                  <div className="channel-desc">Found a bug? Use the form or post in the Bug Reports category with your OS and version.</div>
                  <div className="channel-tag">Include FileFlow version + Windows version</div>
                </div>
              </Link>
              <a href="mailto:hello@file-flow.com" className="channel-card">
                <div className="channel-icon"><Handshake size={18} aria-hidden="true" /></div>
                <div>
                  <div className="channel-name">Partnerships & press</div>
                  <div className="channel-desc">For media inquiries, partnership proposals, or business collaboration.</div>
                  <div className="channel-tag">hello@file-flow.com · We read everything</div>
                </div>
              </a>
            </div>
          </div>
          
          <div className="contact-form-box anim-fade-up">
            <h3>Send us a message</h3>
            <p>We'll get back to you within one business day.</p>
            
            {!submitted ? (
              <form onSubmit={formik.handleSubmit}>
                <div className="form-row" style={{ marginBottom: '1rem' }}>
                  <div className="form-group">
                    <label htmlFor="contact-firstName">First name</label>
                    <input id="contact-firstName" type="text" name="firstName" className="input" placeholder="Ahmed" value={formik.values.firstName} onChange={formik.handleChange} onBlur={formik.handleBlur} />
                    {formik.touched.firstName && formik.errors.firstName && <div style={{ color: 'var(--red)', fontSize: '12.5px', marginTop: '4px' }}>{formik.errors.firstName}</div>}
                  </div>
                  <div className="form-group">
                    <label htmlFor="contact-lastName">Last name</label>
                    <input id="contact-lastName" type="text" name="lastName" className="input" placeholder="Al-Rashidi" value={formik.values.lastName} onChange={formik.handleChange} onBlur={formik.handleBlur} />
                    {formik.touched.lastName && formik.errors.lastName && <div style={{ color: 'var(--red)', fontSize: '12.5px', marginTop: '4px' }}>{formik.errors.lastName}</div>}
                  </div>
                </div>
                
                <div className="form-group">
                  <label htmlFor="contact-email">Email</label>
                  <input id="contact-email" type="email" name="email" className="input" placeholder="you@company.com" value={formik.values.email} onChange={formik.handleChange} onBlur={formik.handleBlur} />
                  {formik.touched.email && formik.errors.email && <div style={{ color: 'var(--red)', fontSize: '12.5px', marginTop: '4px' }}>{formik.errors.email}</div>}
                </div>
                
                <div className="form-group">
                  <label htmlFor="contact-topic">Topic</label>
                  <CustomSelect id="contact-topic" 
                    name="topic"
                    value={formik.values.topic}
                    onChange={formik.handleChange}
                    onBlur={formik.handleBlur}
                    options={[
                      'General question',
                      'Bug report',
                      'Billing / account',
                      'Feature request',
                      'Partnership / press',
                      'Other'
                    ]}
                  />
                </div>
                
                <div className="form-group">
                  <label htmlFor="contact-message">Message</label>
                  <textarea id="contact-message" name="message" className="input" rows={5} placeholder="Tell us what's on your mind..." style={{ resize: 'vertical' }} value={formik.values.message} onChange={formik.handleChange} onBlur={formik.handleBlur}></textarea>
                  {formik.touched.message && formik.errors.message && <div style={{ color: 'var(--red)', fontSize: '12.5px', marginTop: '4px' }}>{formik.errors.message}</div>}
                </div>

                {formError && (
                  <div style={{ padding: '10px 14px', background: 'rgba(248, 113, 113, .1)', border: '1px solid rgba(248, 113, 113, 0.3)', borderRadius: '6px', color: 'var(--red)', fontSize: '13px', marginBottom: '1rem' }}>
                    {formError}
                  </div>
                )}
                
                <button type="submit" disabled={isSubmitting} className="btn-primary btn-loader" style={{ width: '100%' }}>
                  {isSubmitting ? <><Loader size="sm" inline />Send message</> : 'Send message'}
                </button>
              </form>
            ) : (
              <div style={{ textAlign: 'center', padding: '2rem' }}>
                <div className="done-icon"><MailCheck size={26} aria-hidden="true" /></div>
                <h4 style={{ fontFamily: 'var(--display)', fontSize: '20px', fontWeight: 700, color: 'var(--text)', marginBottom: '0.5rem' }}>Message sent!</h4>
                <p style={{ fontSize: '14px', color: 'var(--text-2)' }}>Thanks for reaching out. We'll reply to your email within one business day.</p>
                <div style={{ marginTop: '1.5rem' }}>
                  <Link to="/community" className="btn-ghost btn-sm">Visit the community →</Link>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
