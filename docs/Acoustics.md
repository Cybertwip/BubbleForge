# From bubble motion to a pressure pulse

[Field view](Field.png) · [Numerical checks](../research/field_check.json) · [Default energy ledger](Energy.svg)

The probes follow **one cell and one event**. They show sound emitted by the moving bubble, excluding the incoming drive, echoes and the other 223 cells. Each probe samples the same pulse at a different radius. The receiver model applies its own attenuation and conversion losses once.

## Default result

At 8 Hz per cell and 24 W total bus power, the Low loss event starts with a 33 µm equilibrium radius. It spends 140 nJ across its three drive channels. The trajectory lasts 420 µs in water with assumed density 998 kg/m³ and sound speed 1,480 m/s.

| Probe radius from center | Travel delay | Absolute peak pressure | Peak outward intensity | Most negative intensity |
| ---: | ---: | ---: | ---: | ---: |
| 2 mm | 1.351 µs | 4,520 Pa | 18.50 W/m² | −2.372 W/m² |
| 6 mm | 4.054 µs | 1,507 Pa | 1.699 W/m² | −0.03784 W/m² |
| 12.033 mm | 8.130 µs | 751 Pa | 0.4014 W/m² | −0.002480 W/m² |

The shell pressure peaks at 22.64 µs on the event clock. The shell converts 1.864 nJ of the 5.161 nJ radiated by the bubble to rectified energy. The wall pickup separately delivers 11.154 nJ after rectification. Power management, startup and storage reduce what reaches the battery. The steady deficit of the entire installation is 0.84148 mW under the assumed 0.5 mΩ shared resistance.

## 1. Loaded moving boundary

The [radial solver](../physics/forced_compression.py) uses a weakly compressible [Keller–Miksis model](https://doi.org/10.1121/1.384720). Write $R$ for wall radius, $U=\dot R$, $M=U/c$, and $V=4\pi R^3/3$. The implementation uses the incident pressure evaluated at the bubble and includes its time derivative in the pressure difference.

$$
(1-M) R\dot U + \frac{3}{2}(1-M/3)U^2
= \frac{(1+M)\Delta p}{\rho} + \frac{R}{\rho c}\frac{d\Delta p}{dt}
$$

$$
\Delta p = p_{g0}(R_0/R)^{3\gamma} + p_v + p_h -
\frac{2\sigma}{R} - \frac{4\mu U}{R} - Z_w U - p_\infty - p_{\rm incident}
$$

The effective wall impedance $Z_w$ includes coverage. Its power draw $4\pi R^2 Z_w U^2$ is nonnegative in both directions of motion. The implicit acceleration terms in the pressure derivative move to the left-hand side. The thermal branch obeys

$$
p_h=(\gamma_h-1)E_h/V,\qquad
\dot E_h=P_{\rm heat}-p_h\dot V-E_h/\tau_h .
$$

This is a funded thermal pressure model. It does not simulate plasma ignition or electron dynamics. The radial solver screens excursions, wall Mach number, source work and energy balance before projecting a field.

## 2. Outgoing wave

The [field solver](../physics/acoustic_field.py) takes $R,U,\dot U$ from that same loaded solution. Its source is the volume flow divided by $4\pi$.

$$
q=R^2U,\qquad \dot q=2RU^2+R^2\dot U
$$

A cubic Hermite interpolant preserves both quantities at the adaptive integration knots. Segment boundaries separated by only a few floating-point increments are merged before interpolation. The displayed, reduced traces never drive the physics.

In homogeneous lossless water the exterior velocity potential satisfies the radial wave equation. With quiescent prehistory and an outgoing boundary condition,

$$
\partial_t^2(r\phi)=c^2\partial_r^2(r\phi),\qquad
\phi(r,t)=-q(\tau)/r,\qquad \tau=t-r/c .
$$

The [retarded monopole solution, equations 28–30](https://www3.nd.edu/~atassi/Teaching/AME%2060633/Notes/fundamentals_w.pdf#page=4) gives the following pressure and radial particle velocity. The pressure also matches the [bubble radiation expression](https://eprints.soton.ac.uk/465712/1/983230.pdf#page=66) at the retarded time.

$$
p'=-\rho\partial_t\phi=\frac{\rho\dot q(\tau)}{r},\qquad
u_r=\partial_r\phi=\frac{q(\tau)}{r^2}+\frac{\dot q(\tau)}{cr}
$$

Probes return zero before arrival. The Python sampling API rejects radii inside ten maximum bubble radii, radii beyond the receiver and times after the last solved arrival. The UI map uses a signed square-root color scale to make weak features visible. All numerical readouts use linear physical units.

## 3. Reversible motion and radiation

Using the [instantaneous acoustic intensity and energy density](https://faculty.utrgv.edu/constantine.tarawneh/Acoustics/Handouts/ReviewNotes_Chap1-5.pdf#page=16),

$$
I_r=p'u_r,\qquad e=\frac{p'^2}{2\rho c^2}+\frac{\rho u_r^2}{2},
\qquad \partial_t e + r^{-2}\partial_r(r^2 I_r)=0 .
$$

The near-field velocity can oppose the pressure. Local intensity can therefore become negative, especially at 2 mm. Integrating signed flux over a sphere gives

$$
4\pi r^2 I_r =
\frac{4\pi\rho}{c}\dot q^2
+\frac{d}{d\tau}\left(\frac{2\pi\rho}{r}q^2\right).
$$

The first term is the acoustic power already integrated by the radial ODE. The derivative represents reversible motion and contributes an endpoint correction over a finite interval. Subtracting that correction gives the same radiated energy at each radius. A three-point Gauss–Legendre rule integrates the signed flux on each cubic interval, whose integrand has degree at most five. The worst discrepancy from the ODE across the three default probes is 2.77 parts per million. Neither the flux nor its reversible part adds a second energy credit.

## 4. Frequency content and limits

A one-sided real FFT samples $\dot q$ at 65,536 uniform midpoints. Each bin has weight $(4\pi\rho/c)(\Delta t/N)|\widehat{\dot q}_k|^2$, doubled except at DC and Nyquist. The rectangular window covers one whole event. Its bin spacing is 2.381 kHz. This is the spectrum of one pulse. The 8 Hz firing rate is a separate quantity.

The highest-energy bin is **85.71 kHz**. At least 95% of the modeled radiation lies at or below **230.95 kHz**. The [source compactness parameter](https://ecs.syr.edu/faculty/zigunov/teaching/MAE600_Acoustics/files/04%20-%20Spherical%20Waves%20and%20Sources.pdf#page=26) $2\pi f_{95} R_{\max}/c$ is **0.0564**. The small value supports a compact source approximation for most of this event’s energy. Higher frequencies, nonlinear shocks, reflected waves, shape modes, inter-cell coupling and the actual transducer response require additional models or measurements. The shell efficiency still uses an assumed single-frequency piezo load.

## 5. Independent propagation check

The [finite-difference check](../tools/field_check.py) evolves $\psi=-r\phi$ on a radial grid with $\psi(0,t)=q(t)$, using the source motion alone. Centered time and space differences of the computed potential give pressure and velocity. The outer boundary is beyond the stencil’s domain of dependence. The test covers the first 16.261 µs of emission, including travel to the shell. Pressure and velocity errors below are relative waveform L2 errors. Flux error compares the signed energy crossing the shell during that window.

| Cells to shell | Pressure error | Velocity error | Flux error |
| ---: | ---: | ---: | ---: |
| 192 | 0.14048% | 0.13451% | 0.04723% |
| 384 | 0.04189% | 0.04015% | 0.01181% |
| 768 | 0.01205% | 0.01155% | 0.00295% |

A separate full-event check differentiates a cubic spline fitted to $q$ alone and integrates the squared derivative analytically. It gives **5.160593 nJ**, compared with **5.160608 nJ** in the ODE. The two calculations share a simulated source. They check propagation and numerical consistency. Hardware performance remains unmeasured.

Run the following from the source checkout to reproduce the report and field tests.

~~~sh
python3 -B tools/field_check.py
python3 -B -m unittest discover -s tests -p 'test_*field*.py' -v
~~~

In a desktop batch report the field is under **profile → acoustic_field**. The browser JSON export uses **cumulative_accounting → acoustic_field**. The columns array gives the order of arrival time in seconds, pressure in Pa, radial speed in m/s, signed intensity in W/m² and density in J/m³. The flux integral and spectrum are computed before trace reduction.
