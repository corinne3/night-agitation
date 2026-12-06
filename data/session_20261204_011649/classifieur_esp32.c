// Généré automatiquement par ia.py — 9 variables, profondeur 4
// classes : 0=calme, 1=forte, 2=legere, 3=lever, 4=parole
int classer_periode(const float *x) {
  if (x[3] <= 11.1867f) {  // micro_moy_vs_ref
    if (x[6] <= 0.4007f) {  // z_accel_max3
      if (x[5] <= -1.0964f) {  // z_accel_moy3
        if (x[1] <= -0.3966f) {  // z_radar
          return 0;  // calme
        } else {
          return 2;  // legere
        }
      } else {
        if (x[0] <= -0.0374f) {  // z_accel
          return 0;  // calme
        } else {
          return 0;  // calme
        }
      }
    } else {
      if (x[6] <= 3.2159f) {  // z_accel_max3
        if (x[5] <= 0.9940f) {  // z_accel_moy3
          return 2;  // legere
        } else {
          return 2;  // legere
        }
      } else {
        if (x[7] <= 6.1783f) {  // z_radar_moy3
          return 3;  // lever
        } else {
          return 1;  // forte
        }
      }
    }
  } else {
    if (x[8] <= -0.0046f) {  // z_radar_max3
      return 0;  // calme
    } else {
      if (x[7] <= -0.1548f) {  // z_radar_moy3
        return 4;  // parole
      } else {
        return 4;  // parole
      }
    }
  }
}
