#pragma once

#include "config.h"

#include <Arduino.h>

class DipoleModel;

struct CalibrationData {
    float magnetic_moments[3]; // Magnetic moments for each of the three magnets
    float offsets[6];          // Offsets for x, y, z, rx, ry, rz
};

namespace Calibration {
    enum LoadState {
        NO_FILE_USING_DEFAULTS,
        FROM_FILE,
        CALIBRATION_FAILED,
        CALIBRATION_SUCCESSFUL_SAVED,
        CALIBRATION_SUCCESSFUL_SAVED_FAILED,
    };

    /// Outcome of the latest calibration attempt since boot (RAM only).
    enum Result {
        RESULT_NONE,
        RESULT_OK,
        RESULT_SAVE_FAILED,
        RESULT_NO_SAMPLES,
        RESULT_UNSTABLE,
        RESULT_WEAK_MOMENT,
        RESULT_AT_LIMIT,
    };

    Result get_last_result();
    void set_last_result(Result result);

    /// Values of the rejected attempt that hit a fit bound; see calibration_limits.h for the bits.
    uint16_t get_rejected_limits();
    /// Fit-bound bits for a set of calibration values (moments in A*m^2, offsets in mm and radians).
    uint16_t limits_at_bounds(const float magnetic_moments[3], const float offsets[6]);

    void reset_calibration_data();
    void add_sample(float raw_data[9]);
    uint8_t get_sample_count();
    void get_current_means(float means[9]);
    void get_current_stds(float stds[9]);

    void get_model_func_moments(float* params, float* readings, DipoleModel& model);
    void get_model_func_offsets(float* params, float* readings, DipoleModel& model);

    void solve_least_squares(float* params, int N, const float* target_readings, DipoleModel& model, void (*get_model_func)(float*, float*, DipoleModel&), const float* min_bounds, const float* max_bounds);
    void solve_linear_system(float A[6][6], float* b, float* x, int N);

    bool compute_calibration(float magnetic_moments[3], float offsets[6], DipoleModel& dipoleModel);

    bool save_calibration_data(const CalibrationData& data);
    bool load_calibration_data(CalibrationData& data);
    /// False when no calibration file is stored or the filesystem is not mounted.
    bool calibration_data_exists();
    bool delete_calibration_data();
    bool reset_calibration(DipoleModel& dipole_model);
}