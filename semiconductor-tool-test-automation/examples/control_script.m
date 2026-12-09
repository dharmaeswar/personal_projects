function setpoint = ramp_chamber(target_temp, dwell_s)
% RAMP_CHAMBER Ramp the chamber to a target temperature.
%   target_temp : desired chamber temperature in Celsius
%   dwell_s     : hold time in seconds once at temperature

    setpoint = target_temp;
    current = read_sensor('chamber_temp');
    while abs(current - target_temp) > 0.5
        step_heater(target_temp);
        current = read_sensor('chamber_temp');
    end
    pause(dwell_s);
    log_line('ramp complete');
    eval(['disp(''done'');']);
    disp(result_temp);
end
