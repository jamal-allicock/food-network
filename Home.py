import requests
import sqlite3
import streamlit as st
import pandas as pd
import os
from google.cloud import bigquery
import googlemaps
import math
import numpy as np
import re
import random
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
url = "https://maps.googleapis.com/maps/api/distancematrix/json"
API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")


wait_times_min = {"Burger":["McDonald's", "Wendy's", "Burger King", "A&W"], "Pizza": ["Pizza Pizza", "Pizza Hut", "Domino's Pizza", "Pizza Nova"], "Other":["Subway", "Popeyes"]}


def randomize_driver_coord(lat,lng):
    # Condition to check if location is above lake ontario
    while True:
        new_lat=random.uniform(lat-0.05, lat+0.05)
        new_lng=random.uniform(lng-0.05,lng+0.05)
        if new_lat>43.631222:
            return [new_lat,new_lng]

def return_prep_time(rest):
    for key in wait_times_min.keys():
        if rest in wait_times_min[key]:
            if key=="Burger":
                return 5
            if key=="Pizza":
                return 20
            if key=="Other":
                return 10
            
def sin_wave(hour):
    peak=1.1
    trough=0.12731335871544447
    midpoint=(trough+peak)/2
    a = (peak-trough)/2
    
    B = 2*(np.pi)/24

    C = 12 # (18 - 6)
    return a* np.sin(B*(hour - C)) + midpoint

def convert_json_minutes(data):
    count = re.search(r'\d+', data["rows"][0]["elements"][0]["duration"]["text"]).group()
    count = int(count)
    
    # Poisson distribution
    # P(At least one driver will be available within 1 minute) = 1 - P(0 drivers will be available within 1 minute) 
    
    current_hour = datetime.now().hour

    # Use sinusodal function to get the average number of drivers that'll be available at the current time within 1 minute
    lambd = sin_wave(current_hour)
    
    # We are using a 95% confidence interval to solve for the total time it'll take to find a driver 
    total_time = math.log(1-0.95)/(-lambd)

    # Round up
    st.write(int(math.ceil(total_time)))
    return int(math.ceil(total_time))+count
    
def driver_distance_rest_time(driver_coord, rest_coord):
    params = {
        "origins": str(driver_coord[0])+","+str(driver_coord[1]),
        "destinations": str(rest_coord[0])+","+str(rest_coord[1]),
        "mode": "driving",
        "key": API_KEY
    }
    response = requests.get(url, params=params)
    return convert_json_minutes(response.json())
        

API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")

client = bigquery.Client.from_service_account_json("infra-falcon-463700-m1-f793bcd73c4e.json")
gmaps = googlemaps.Client(key=API_KEY)



food_options = ["McDonald's", "Wendy's", "Burger King", "A&W","Pizza Pizza", "Pizza Hut", "Domino's Pizza", "Pizza Nova", "Subway", "Popeyes"]

restaurant = st.selectbox("Select the restaurant the client will order from", food_options)

delivery_address = st.text_input("Enter the address to be delivered")


if st.button("Press to see distance"):
    # Delivery Address
    geocode_result = gmaps.geocode(delivery_address)
    lat = geocode_result[0]['geometry']['location']['lat']
    lng = geocode_result[0]['geometry']['location']['lng']
    
    # Query to pull restaurant info and its coordinates
    query = """
            SELECT * FROM infra-falcon-463700-m1.toronto_fastfood_data.fast_food_locations
            WHERE `Establishment Name` = @req_restaurant
            """
    # Fill placeholder to search for all requested restaurants
    job_config = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ScalarQueryParameter("req_restaurant", "STRING", restaurant)]
    )
    
    
    df=client.query(query, job_config=job_config).to_dataframe()
    
    df["x_diff"]=df["Longitude"]-lng
    df["y_diff"] = df["Latitude"]-lat
    df["diff"]=(df["x_diff"]) ** 2 + (df["y_diff"]) ** 2
    df["diff"]=(df["x_diff"])**(1/2)
    
    # Find closest restaurant
    idx_min = df["diff"].idxmin()
    df=df.iloc[idx_min]
    

    params = {
        "origins": str(lat)+","+str(lng),
        "destinations": str(df["Latitude"])+","+str(df["Longitude"]),
        "mode": "driving",
        "key": API_KEY
    }
    driver_loc=randomize_driver_coord(df["Latitude"], df["Longitude"])
    
    # This takes into account the time it takes to find a driver,
    # And the time it takes for the driver to get to the restaurant
    driver_to_restaurant_time=driver_distance_rest_time(driver_loc, [df["Latitude"], df["Longitude"]])
    st.write(df)
    
    # Get travel info from restaurant to destination
    response = requests.get(url, params=params)
    data=response.json()
   
    # Calculate prep time
    prep_time = return_prep_time(restaurant)
    
    # This is the time it takes for the driver to deliver the order to the restaurant.
    driver_delivery_time = int(re.search(r'\d+', data["rows"][0]["elements"][0]["duration"]["text"]).group())#convert_json_minutes(data)

    # If the driver will be ready before the meal is done, take the standard prep time. If vice versa, take the time it'll take to find a driver, and pick up the food.
    time_to_pickup = max(driver_delivery_time, prep_time)
    
    st.write("ETA of the driver to pick up order: " + str(time_to_pickup) + " mins")
    st.write("ETA of the driver delivery: " + str(driver_delivery_time) + " mins")
    st.write("Total ETA: " + str(driver_delivery_time + time_to_pickup) + " mins")

