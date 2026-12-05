"""Printing simulation metrics (CSV rows use ';' as the separator)."""


def print_energy_consumption(simulation, current_time):
    print(f"--- zuzycie energii (t={current_time} ms) ---")
    for address, consumed_power in simulation.get_power_consumption().items():
        print(f"  urzadzenie {address}: {consumed_power:.4f} uAh")


def print_final_individual_delivery_time(simulation):
    """Average delivery time of the delivered individual messages - meaningful only at the end of the run."""
    print(f"sredni czas dostarczenia wiadomosci indywidualnych: {simulation.get_average_individual_delivery_time()/1000:.2f} s")


def print_final_bytes_sent_and_received(simulation):
    """Total bytes sent and received by every device since t=0 - meant for the end of the run."""
    print("adres;bajty wyslane;bajty odebrane")
    for address, device in simulation.devices.items():
        print(f"{address};{device.bytes_sent};{device.bytes_received}")


def print_metrics_csv_header(simulation):
    """Header for print_metrics_csv_row. The dead device column is printed only when devices are shut
    down after running out of energy - otherwise an empty battery has no effect."""
    header = ("czas [min];wspolczynnik dostarczenia indywidualnego;wspolczynnik potwierdzonego dostarczenia indywidualnego;"
              "sredni czas w sieci indywidualny;wariancja czasu w sieci indywidualnego;srednia zajetosc pamieci;"
              "wariancja zajetosci pamieci;odsetek urzadzen zajetych w ponad 90%;wspolczynnik dostarczenia grupowego;"
              "sredni zasieg grupowy;wariancja zasiegu grupowego;srednie zuzycie energii na komunikacje;"
              "wariancja zuzycia energii na komunikacje;srednie bajty wyslane;wariancja bajtow wyslanych;"
              "srednie bajty odebrane;wariancja bajtow odebranych")
    if simulation.shut_down_devices_without_energy:
        header += ";odsetek urzadzen bez energii"
    print(header)


def print_metrics_csv_row(simulation, current_time):
    """One CSV row with all metrics at current_time."""
    row = (f"{current_time/60000:g};"
           f"{simulation.get_individual_delivery_ratio(current_time):.4f};"
           f"{simulation.get_individual_confirmed_delivery_ratio(current_time):.4f};"
           f"{simulation.get_average_individual_time_in_network(current_time)/1000:.2f};"
           f"{simulation.get_individual_time_in_network_variance(current_time)/1_000_000:.2f};"
           f"{simulation.get_average_memory_usage(current_time):.4f};"
           f"{simulation.get_memory_usage_variance(current_time):.6f};"
           f"{simulation.get_high_memory_usage_device_ratio(current_time):.4f};"
           f"{simulation.get_group_delivery_ratio(current_time):.4f};"
           f"{simulation.get_average_group_reach_ratio(current_time):.4f};"
           f"{simulation.get_group_reach_ratio_variance(current_time):.6f};"
           f"{simulation.get_average_communication_energy_cost(current_time):.4f};"
           f"{simulation.get_communication_energy_cost_variance(current_time):.6f};"
           f"{simulation.get_average_bytes_sent():.2f};"
           f"{simulation.get_bytes_sent_variance():.6f};"
           f"{simulation.get_average_bytes_received():.2f};"
           f"{simulation.get_bytes_received_variance():.6f}")
    if simulation.shut_down_devices_without_energy:
        row += f";{simulation.get_dead_device_ratio():.4f}"
    print(row)
